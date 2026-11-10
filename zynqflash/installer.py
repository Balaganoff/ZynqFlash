"""Installation orchestration around the qualified 0.3 NAND transaction engine.

Factory bootstrap is deliberately separate from source-OS SSH assumptions.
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
        raise ValueError('factory UART bootstrap is not qualified for this profile')
    SSH(target).guard_write()  # protect reference before any reset or console command
    from .legacy_fit import compatible_fit
    legacy=Path(state)/'recovery-legacy.itb'
    legacy.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    legacy.write_bytes(compatible_fit(Path(recovery).read_bytes()))
    with Bootloader(port, settings[profile.board_id], Path(state)/'bootstrap-uart.bin') as boot:
        print('Waiting for original U-Boot. If stock SSH is unavailable, reset the board once.', flush=True)
        boot.stop_autoboot(reboot=(lambda: boot.reboot_stock(stock_password)) if stock_password is not None else reboot)
        (Path(state)/'source-environment.json').write_text(json.dumps({'observed_before_reboot':getattr(boot,'source_evidence',[]),'note':'An unobserved source OS is not proof of factory installation'},indent=2)+'\n')
        address = boot.load_ram(legacy, lambda n,t: print(f'RAM installer: {n}/{t}', flush=True))
        boot.boot_fit(address)
        trace = boot.until(lambda b: b'login:' in b or b'Kernel panic' in b, 120)
        if b'Kernel panic' in trace:
            raise BootstrapError('RAM installer kernel panic; NAND was not written')
        return prepare_access(boot,target,state,identity,prefix)


def install(ssh, profile, package, *, variant, state, apply=False, board_id=None,
            audit_tool=None, reboot=True, components=None, config=None, admin_password=None):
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
        if config and hashlib.sha256(Path(config).read_bytes()).digest()!=hashlib.sha256((Path(directory)/'buildroot.config').read_bytes()).digest():
            raise ValueError('custom Buildroot config does not match ready package; build a matching package before installation')
        if data['variant'] != variant:

            raise ValueError('firmware variant differs from requested variant')
        info=inspect(ssh);measured=qualify(profile,info)
        boot=Path(directory)/'boot-image.bin';size=boot.stat().st_size
        mtd=measured['boot-area']['device']
        boot_sha=ssh.run(f'nanddump -q --bb=skipbad -s 0 -l {size} /dev/{mtd} | head -c {size} | sha256sum',timeout=120).split()[0]
        identity=fingerprint(profile,info,boot_sha)
        plan={'profile':profile.board_id,'variant':variant,'target':ssh.host,
              'compatibility_id':identity,'id_is_unique_serial':False,
              'backup':str(state/'nand-backup'),'recovery':str(state/'recovery.itb'),
              'boot_chain':'preserved by the 0.3 engine','apply':apply}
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
        if apply and variant=='sdr' and (Path(directory)/'admin-defaults.json').is_file():
            from .engines.nand import enter_ram
            import secrets
            enter_ram(ssh)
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
        result=flash(ssh,profile,directory,apply=apply,backup_dir=state/'nand-backup',log=log,audit_tool=audit_tool)
        if not apply:return result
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
    print('Install Linux or SDR Receiver from factory NAND')
    print('V1.3 factory bootstrap is under physical qualification; V1.2 factory bootstrap is not qualified.')
    target=ask('Board IPv4 address')
    profile=ask('Hardware profile','antminer-s9-xc7010-v1.3')
    variant=ask('Variant linux/sdr','sdr')
    components=ask('Additional ready-package components (comma separated; blank uses base)')
    ports=sorted(Path('/dev/serial/by-id').glob('*'))
    for port in ports:print('UART: '+str(port))
    port=ask('USB-UART path',str(ports[0]) if len(ports)==1 else '')
    password=getpass.getpass('Factory console password (blank: wait for physical reset): ')
    args=['install','--target',target,'--profile',profile,'--variant',variant,
          '--bootstrap','uart','--port',port,'--apply']
    if components:args+=['--components',components]
    variable='ZYNQFLASH_INTERACTIVE_STOCK_PASSWORD'
    saved=os.environ.get(variable)
    try:
        if password:
            os.environ[variable]=password;args+=['--stock-password-env',variable]
        return main(args)
    finally:
        if saved is None:os.environ.pop(variable,None)
        else:os.environ[variable]=saved
