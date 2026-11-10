"""Installation orchestration around the qualified 0.3 NAND transaction engine.

Stock-board installation bootstrap is separate from source-OS SSH assumptions.
"""
from __future__ import annotations
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import shutil
import time
from . import firmware
from .engines.nand import flash, journal
from .hardware.detect import inspect, qualify
from .hardware.ssh import SSH
from .hardware.bootloader import Bootloader, BootstrapError


def fingerprint(profile, inventory, boot_sha):
    """Compatibility fingerprint, not a silicon-unique serial number."""
    fields = {'profile': profile.board_id, 'boot_sha256': boot_sha,
              'compatible': inventory['compatible'],
              'mtd': [{k: m[k] for k in ['offset','size','erasesize','writesize','oobsize','ecc_strength','ecc_step_size']}
                      for m in inventory['mtd']]}
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def prepare_access(boot, target, state, identity=None, prefix=24):
    """Provision fresh RAM keys via the physically attached UART, pin host key."""
    address = ipaddress.IPv4Interface(f'{target}/{prefix}')
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    if identity:
        identity = Path(identity).expanduser()
    else:
        identity = state/'identity'
        if not identity.exists():
            subprocess.run(['ssh-keygen','-q','-t','ed25519','-N','','-f',str(identity)],check=True)
    public = subprocess.run(['ssh-keygen','-y','-f',str(identity)],check=True,capture_output=True,text=True).stdout.strip()
    if not public.startswith(('ssh-ed25519 ', 'ssh-rsa ', 'ecdsa-')):
        raise ValueError('unsupported SSH public key')
    boot.send(b'root\r')
    boot.until(lambda b: bool(re.search(rb'[#] ?$', b)), 15)
    boot.send(b'stty -echo\r')
    boot.until(lambda b: bool(re.search(rb'[#] ?$', b)), 5)
    # Host CSPRNG seed is per-installation, transmitted only with echo and logging off.
    seed = os.urandom(256).hex()
    script = "set -e\nmkdir -p /run/zf-seed /root/.ssh /etc/dropbear\nchmod 700 /root/.ssh /run/zf-seed\n"
    script += "printf %s " + shlex.quote(seed) + " | xxd -r -p > /run/zf-seed/seed.credit\nseedrng -d /run/zf-seed\nrm -rf /run/zf-seed\n"
    script += "printf '%s\\n' " + shlex.quote(public) + " > /root/.ssh/authorized_keys\nchmod 600 /root/.ssh/authorized_keys\n"
    boot.shell(script, sensitive=True)
    config = f'auto lo\niface lo inet loopback\nauto eth0\niface eth0 inet static\n address {address.ip}\n netmask {address.netmask}\n'
    script = f'''set -e
killall udhcpc 2>/dev/null || true
sleep 1
ip link set eth0 up
ip -4 addr flush dev eth0
ip addr add {address} dev eth0
printf %s {shlex.quote(config)} > /etc/network/interfaces
[ -f /etc/dropbear/dropbear_ed25519_host_key ] || dropbearkey -t ed25519 -f /etc/dropbear/dropbear_ed25519_host_key >/dev/null
pidof dropbear >/dev/null || dropbear -r /etc/dropbear/dropbear_ed25519_host_key
# rcS may remount /run after /init; establish the marker only after startup.
echo ZYNQFLASH_RAM_READY > /run/zynqflash-state
test -z "$(ls /sys/class/ubi/ubi[0-9]/mtd_num 2>/dev/null)"
dropbearkey -y -f /etc/dropbear/dropbear_ed25519_host_key
'''
    output = boot.shell(script, timeout=90)
    match = re.search(r'^ssh-ed25519 [A-Za-z0-9+/=]+', output, re.M)
    if not match:
        raise BootstrapError('RAM SSH host key not obtained through UART')
    known_hosts = state/'known_hosts'
    known_hosts.write_text(f'{target} {match[0]}\n')
    known_hosts.chmod(0o600)
    return SSH(target, known_hosts, identity)


def bootstrap(target, profile, recovery, state, port, identity=None, prefix=24, reboot=None, stock_password=None):
    settings = json.loads((Path(__file__).parent/'data/bootstrap-profiles.json').read_text())
    if profile.board_id not in settings:
        raise ValueError('UART installation bootstrap is not qualified for this profile')
    transport=SSH(target)
    transport.guard_write()  # protect reference before any reset or console command
    target=transport.host
    address=ipaddress.IPv4Interface(f'{target}/{prefix}')
    if address.network.prefixlen<31 and address.ip in {address.network.network_address,address.network.broadcast_address}:
        raise ValueError('UART target must be a usable IPv4 host address')
    from .legacy_fit import compatible_fit
    legacy=Path(state)/'recovery-legacy.itb'
    legacy.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    legacy.write_bytes(compatible_fit(Path(recovery).read_bytes()))
    with Bootloader(port, settings[profile.board_id], Path(state)/'bootstrap-uart.bin') as boot:
        print('Waiting for the board U-Boot. If source-system SSH is unavailable, reset the board once.', flush=True)
        boot.stop_autoboot(reboot=(lambda: boot.reboot_stock(stock_password)) if stock_password is not None else reboot)
        observation=Path(state)/'source-environment.json'
        if getattr(boot,'source_evidence',[]) or not observation.exists():
            observation.write_text(json.dumps({'observed_before_reboot':getattr(boot,'source_evidence',[]),'note':'Source operating system was not independently identified'},indent=2)+'\n')
        address = boot.load_ram(legacy, lambda n,t: print(f'RAM installer: {n}/{t}', flush=True))
        boot.boot_fit(address)
        trace = boot.until(lambda b: b'login:' in b or b'Kernel panic' in b, 120)
        if b'Kernel panic' in trace:
            raise BootstrapError('RAM installer kernel panic; NAND was not written')
        return prepare_access(boot,target,state,identity,prefix)


def snapshot_persistent_data(ssh, state):
    """Save a hash-indexed /data archive on the host before a layout migration."""
    import tarfile
    from pathlib import PurePosixPath
    from .manifest import sha256_file
    state=Path(state);state.mkdir(parents=True,exist_ok=True,mode=0o700)
    mount=ssh.run("awk '$2==\"/data\" {print $3}' /proc/mounts").strip()
    if mount!='ubifs':raise ValueError('layout migration requires /data mounted as UBIFS; no NAND write planned')
    ssh.run('sync')
    files=ssh.run("cd /data && find . -type f ! -name .zynqflash-data-v1 -exec sha256sum {} \\; | sort",timeout=120)
    archive=state/'data-snapshot.tar'
    if archive.exists():archive.unlink()
    ssh.download('tar -C /data -cf - .',archive,timeout=1800)
    if archive.stat().st_size==0:raise ValueError('persistent data archive is empty')
    with tarfile.open(archive,'r:') as tar:
        members=tar.getmembers()
        if len(members)>100000:raise ValueError('persistent data archive has too many entries')
        for member in members:
            path=PurePosixPath(member.name)
            if path.is_absolute() or '..' in path.parts:raise ValueError('unsafe path in persistent data archive')
            if not (member.isfile() or member.isdir() or member.issym()):raise ValueError('unsupported special file in persistent data archive')
            if member.issym():
                target=PurePosixPath(member.linkname)
                if target.is_absolute() or '..' in target.parts:raise ValueError('unsafe symlink in persistent data archive')
    digest=sha256_file(archive)
    manifest={'format':'zynqflash-data-snapshot-v1','sha256':digest,'size_bytes':archive.stat().st_size,'file_hashes':files}
    record=state/'data-snapshot.json';record.write_text(json.dumps(manifest,indent=2)+'\n');record.chmod(0o600);archive.chmod(0o600)
    return {'path':archive,'manifest':manifest,'manifest_path':record}


def install(ssh, profile, package, *, variant, state, apply=False, board_id=None,
            audit_tool=None, reboot=True, components=None, config=None, admin_password=None,data_size='auto',data_snapshot=None):
    state=Path(state);state.mkdir(parents=True,exist_ok=True,mode=0o700)
    log=state/'transaction.jsonl'
    with tempfile.TemporaryDirectory(prefix='zynqflash-install-') as directory:
        firmware.unpack(package,directory)
        data=firmware.verify(directory,profile)
        if components:
            from .configuration import COMPONENTS
            requested={x.strip() for x in components.split(',') if x.strip()}
            unknown=requested-COMPONENTS.keys()
            if unknown:raise ValueError('unknown components: '+', '.join(sorted(unknown)))
            built=set((Path(directory)/'buildroot.config').read_text().splitlines())
            missing=[name for name in sorted(requested) if any(symbol+'=y' not in built for symbol in COMPONENTS[name])]
            if missing:raise ValueError('ready package lacks requested build-time components: '+', '.join(missing))
        if config and hashlib.sha256(Path(config).read_bytes()).hexdigest() not in {hashlib.sha256((Path(directory)/'buildroot.config').read_bytes()).hexdigest(),data.get('provenance',{}).get('requested_config_sha256')}:
            raise ValueError('custom Buildroot config does not match ready package; build a matching package before installation')
        if data['variant'] != variant:

            raise ValueError('firmware variant differs from requested variant')
        if (data.get('storage_layout') or {}).get('requested_mode') != data_size:
            raise ValueError('firmware /data layout differs from --data-size; rebuild a package with the requested layout')
        info=inspect(ssh);measured=qualify(profile,info)
        boot=Path(directory)/'boot-image.bin';size=boot.stat().st_size
        mtd=measured['boot-area']['device']
        boot_sha=ssh.run(f'nanddump -q --bb=skipbad -s 0 -l {size} /dev/{mtd} | head -c {size} | sha256sum',timeout=120).split()[0]
        identity=fingerprint(profile,info,boot_sha)
        plan={'profile':profile.board_id,'variant':variant,'target':ssh.host,
              'compatibility_id':identity,'id_is_unique_serial':False,
              'backup':str(state/'nand-backup'),'recovery':str(state/'recovery.itb'),
              'boot_chain':'preserved by the 0.3 engine','data_size':(data.get('storage_layout') or {}).get('data_volume'),'apply':apply}
        plan['layout_transition_required']=bool(data_snapshot) or info.get('partition_layout')!='current'
        if board_id and board_id!=identity:
            raise ValueError('expected board compatibility identifier mismatch; no NAND write')
        print(json.dumps(plan,indent=2),flush=True)
        journal(log,'install_plan',**plan)
        # Ensure recovery exists locally before handing control to the flash transaction.
        import shutil
        recovery=Path(directory)/'recovery.itb'
        if not recovery.is_file():
            raise ValueError('package does not include an independent RAM recovery image')
        shutil.copyfile(recovery,state/'recovery.itb')
        if apply and variant=='sdr' and not data_snapshot and (Path(directory)/'admin-defaults.json').is_file():
            from .engines.nand import enter_ram
            import secrets
            enter_ram(ssh)
            # Migrate the metadata of our shipped roles while preserving receiver settings.
            for role in ['sdr','diagnostic','analyzer','home','transceiver']:
                remote='/etc/websdr/profiles.d/'+role+'.json'
                text=ssh.run('cat '+remote+' 2>/dev/null || true')
                if text.strip():
                    document=json.loads(text)
                    if document.get('board')!=profile.board_id:
                        document['board']=profile.board_id
                        with tempfile.NamedTemporaryFile(mode='w') as updated:
                            json.dump(document,updated,indent=2);updated.flush()
                            ssh.upload(updated.name,remote)
            existing=ssh.run('test ! -f /etc/websdr/admin.json || echo present').strip()
            if not existing or admin_password is not None:
                defaults=json.loads((Path(directory)/'admin-defaults.json').read_text())
                credential=admin_password or secrets.token_urlsafe(24)
                if not credential or '\n' in credential or '\r' in credential:raise ValueError('invalid admin password')
                defaults['admin_password']=credential
                private=state/'access.json'
                fd=os.open(private,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
                with os.fdopen(fd,'w') as out:
                    json.dump({'target':ssh.host,'sdr_admin_password':credential},out)
                with tempfile.NamedTemporaryFile(mode='w') as out:
                    json.dump(defaults,out);out.flush()
                    ssh.run('mkdir -p /etc/websdr',mutate=True)
                    ssh.upload(out.name,'/etc/websdr/admin.json')
                print('SDR administrator access saved privately in '+str(private),flush=True)
        result=flash(ssh,profile,directory,apply=apply,backup_dir=state/'nand-backup',log=log,audit_tool=audit_tool,data_snapshot=data_snapshot)
        result['layout_transition_required']=bool(data_snapshot) or info.get('partition_layout')!='current'
        if not apply:return {**result,'compatibility_id':identity,'id_is_unique_serial':False}
        if reboot:
            try:ssh.run('reboot',mutate=True,timeout=10)
            except Exception:pass
            end=time.monotonic()+180;last=''
            while time.monotonic()<end:
                time.sleep(3)
                try:
                    current=inspect(ssh);qualify(profile,current)
                    if current['root_type']!='ubifs':raise ValueError('root is not NAND UBIFS')
                    installed=json.loads(ssh.run('cat /etc/zynqflash/installation.json'))
                    if installed['variant']!=variant:raise ValueError('installed variant mismatch')
                    if current.get('mmc','').strip():raise ValueError('SD is present; NAND autonomy not established')
                    if (data.get('storage_layout') or {}).get('data_volume'):
                        storage_status=ssh.run("set -e; grep -q ' /data ubifs ' /proc/mounts; ubinfo -d 0 -N data; df -k /data")
                        if 'data' not in storage_status:raise ValueError('/data UBI volume is missing after boot')
                        installed['data_volume_verified']=True
                        installed['data_mount_status']=storage_status
                    if variant=='sdr':
                        from .verification import web_services
                        installed['web']=web_services(ssh.host,8073)
                    journal(log,'post_boot_verified',installation=installed,inventory=current)
                    return {**result,'boot_verified':True,'compatibility_id':identity}
                except Exception as exc:last=str(exc)
            raise RuntimeError('post-install boot verification timed out: '+last)
        return result


def guided_install():
    """Owner-facing setup; firmware files are selected from the bundled catalog."""
    import getpass
    from .cli import main
    def ask(label, default=''):
        value=input(label+(f' [{default}]' if default else '')+': ').strip()
        return value or default
    print('Install Linux or SDR Receiver to NAND')
    print('A stock NAND system can be bootstrapped through the qualified UART/U-Boot RAM installer.')
    target=ask('Board IPv4 address')
    variant=ask('Variant linux/sdr','sdr')
    components=ask('Additional components (comma separated; blank uses base)')
    data_size=ask('Persistent /data size (auto, none, or e.g. 48M)','auto')
    ports=sorted(Path('/dev/serial/by-id').glob('*'))
    port=''
    if len(ports)==1:
        port=str(ports[0]);print('UART selected: '+port)
    elif len(ports)>1:
        for candidate in ports:print('UART: '+str(candidate))
        port=ask('Select USB-UART path')
    password=getpass.getpass('Source-system console password for UART bootstrap (blank if unavailable): ')
    args=['install','--target',target,'--variant',variant,'--apply']
    if port:args+=['--port',port]
    if components:args+=['--components',components]
    args+=['--data-size',data_size]
    variable='ZYNQFLASH_INTERACTIVE_CONSOLE_PASSWORD'
    saved=os.environ.get(variable)
    try:
        if password:
            os.environ[variable]=password;args+=['--console-password-env',variable]
        return main(args)
    finally:
        if saved is None:os.environ.pop(variable,None)
        else:os.environ[variable]=saved


def probe_factory(port,state,password=None,reboot=None):
    """Find a single qualified profile through actual original-U-Boot measurements."""
    settings=json.loads((Path(__file__).parent/'data/bootstrap-profiles.json').read_text())
    if not settings:raise ValueError('no qualified UART bootstrap profiles')
    state=Path(state);state.mkdir(parents=True,exist_ok=True,mode=0o700)
    with Bootloader(port,next(iter(settings.values())),state/'factory-probe-uart.bin') as boot:
        print('Measuring bootloader, RAM, NAND and PS device ID through UART',flush=True)
        boot.stop_autoboot(reboot=(lambda:boot.reboot_stock(password)) if password is not None else reboot)
        matches=[]
        for name,configuration in settings.items():
            boot.settings=configuration
            try:measurement=boot.inventory()
            except BootstrapError:continue
            matches.append((name,measurement))
        if len(matches)!=1:raise ValueError('no unique qualified factory profile; no NAND write was sent')
        (state/'hardware-probe.json').write_text(json.dumps({'profile':matches[0][0],'measurements':matches[0][1],'pcb_silkscreen_identified':False},indent=2)+'\n')
        (state/'source-environment.json').write_text(json.dumps({'observed_before_reboot':getattr(boot,'source_evidence',[])},indent=2)+'\n')
        return matches[0][0]


def run_install(a,root):
    """Select an authenticated SSH or original-U-Boot UART path automatically."""
    from datetime import datetime,timezone
    from .cli import profile,connect,audit_tool
    from .catalog import ready_package
    from .access import remember
    root=Path(root)
    state=Path(a.state_dir or root/'build/stage15/install'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    def credential(variable):
        if not variable:return None
        if variable not in os.environ:raise ValueError('credential environment variable is not set: '+variable)
        return os.environ[variable]
    password=credential(a.stock_password_env);admin_password=credential(a.admin_password_env)
    ssh=connect(a)
    if a.apply:ssh.guard_write()
    measured=None;authenticated=False;ours=False
    if a.bootstrap in {'auto','ssh'} or not a.profile:
        try:
            installed=ssh.run('cat /etc/zynqflash/installation.json 2>/dev/null || true',timeout=10)
            authenticated=True
            if installed.strip():
                json.loads(installed);measured=inspect(ssh);ours=True
            else:
                candidate=inspect(ssh)
                if candidate.get('ram_state')=='ZYNQFLASH_RAM_READY' and candidate.get('root_type') in {'rootfs','tmpfs'}:
                    measured=candidate;ours=True
        except Exception:pass
    mode=a.bootstrap
    if mode=='auto':mode='ssh' if ours else 'uart'
    if mode=='ssh' and not ours:raise ValueError('SSH migration requires ZynqFlash Linux or a qualified RAM installer; use auto/UART to bootstrap an existing stock system')
    pr=profile(a.profile) if a.profile else None
    if pr is None and measured is not None:
        matches=[]
        for path in sorted((Path(__file__).parent/'data').glob('antminer*.json')):
            candidate=profile(str(path))
            try:qualify(candidate,measured)
            except ValueError:continue
            matches.append(candidate)
        if len(matches)==1:pr=matches[0]
    if pr is not None and measured is not None:qualify(pr,measured)
    def reboot():
        try:ssh.run('reboot',mutate=True,timeout=10)
        except Exception:pass
    callback=reboot if a.reboot_from_ssh or (mode=='uart' and authenticated) else None
    migrate_legacy=(mode=='ssh' and ours and measured is not None and measured.get('partition_layout')!='current')
    data_snapshot=None
    if migrate_legacy and a.apply:
        data_snapshot=snapshot_persistent_data(ssh,state)
        if not authenticated:raise ValueError('cannot verify the current platform installation before changing its NAND map')
        mode='uart'
        callback=reboot
    if mode=='uart':
        if not a.apply:raise ValueError('UART detection/bootstrap requires --apply for the reboot/RAM step; no NAND write occurs before the transaction plan')
        if not a.port:
            ports=sorted(Path('/dev/serial/by-id').glob('*'))
            if len(ports)!=1:raise ValueError('select one stable UART using --port; multiple or no serial adapters found')
            a.port=str(ports[0])
        if pr is None:
            pr=profile(probe_factory(a.port,state,password,callback))
            callback=None;password=None  # probe leaves the original U-Boot at its prompt
    if pr is None:raise ValueError('hardware profile is ambiguous; select --profile explicitly')
    print('Compatible hardware profile: '+pr.board_id+'; transport: '+mode,flush=True)
    package=a.package
    if not package:package=ready_package(root,pr.board_id,a.variant)
    from .pipeline import build_custom
    # A ready image without the requested storage volume is repacked automatically
    # from the already qualified kernel/DTB/boot inputs.
    package=build_custom(root,pr,a.variant,package,components=a.components,config=a.config,data_size=a.data_size)
    if mode=='uart':
        with tempfile.TemporaryDirectory() as directory:
            firmware.unpack(package,directory);firmware.verify(directory,pr)
            state.mkdir(parents=True,exist_ok=True,mode=0o700)
            recovery=state/'recovery.itb';shutil.copyfile(Path(directory)/'recovery.itb',recovery)
        ssh=bootstrap(a.target,pr,recovery,state,a.port,a.identity,a.prefix,callback,password)
    if a.apply and mode=='uart':remember(root,ssh,state)
    result=install(ssh,pr,package,variant=a.variant,state=state,apply=a.apply,
                   board_id=a.board_id,audit_tool=audit_tool() if a.apply else None,
                   components=a.components,config=a.config,admin_password=admin_password,data_size=a.data_size,
                   data_snapshot=data_snapshot)
    if a.apply:remember(root,ssh,state)
    return result
