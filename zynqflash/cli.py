from __future__ import annotations
import argparse
import json
import shlex
import subprocess
import sys
import tempfile
from datetime import datetime,timezone
from pathlib import Path
from . import __version__,backup,builder,firmware
from .profile import BoardProfile
from .hardware.ssh import SSH
from .hardware.detect import inspect,qualify
from .engines.nand import flash,enter_ram,restore
from .workspace import workspace
ROOT=workspace()

def profile(name):
    name=name or 'antminer-s9-xc7010-v1.3'
    path=Path(name)
    if not path.is_file():path=Path(__file__).parent/'data'/(name+'.json')
    return BoardProfile.load(path)

def connect(a):
    if not a.target:raise ValueError('--target is required')
    return SSH(a.target,a.known_hosts,a.identity)

def audit_tool():
    packaged=Path(__file__).parent/'resources/mtd-badblock-map.armv7'
    if packaged.is_file():
        from .manifest import sha256_file
        metadata=json.loads((Path(__file__).parent/'data/target-tools.json').read_text())
        if sha256_file(packaged)!=metadata[packaged.name]['sha256']:raise ValueError('packaged target audit tool checksum mismatch')
        return packaged
    dest=ROOT/'build/stage14/mtd-badblock-map'
    if not dest.exists():
        dest.parent.mkdir(parents=True,exist_ok=True)
        cross=ROOT/'build/toolchains/armv7-eabihf--glibc--stable-2026.08-1/bin/arm-buildroot-linux-gnueabihf-gcc'
        subprocess.run([str(cross),'-O2',str(Path(__file__).parent/'resources/mtd_badblock_map.c'),'-o',str(dest)],check=True)
    return dest

def parser():
    p=argparse.ArgumentParser(prog='zynqflash',description='Profile-driven Buildroot/Linux and SDR NAND installer')
    p.add_argument('--version',action='version',version=__version__)
    sub=p.add_subparsers(dest='command')
    install=sub.add_parser('install',help='plan/apply a firmware package using the existing NAND engine')
    install.add_argument('--target',required=True)
    install.add_argument('--profile',required=True,help='explicit hardware profile; automatic PCB revision detection is not proven')
    install.add_argument('--variant',choices=['linux','sdr'],required=True)
    install.add_argument('--components',help='require these build-time components in the ready package')
    install.add_argument('--config',help='require this exact Buildroot config in the ready package')
    install.add_argument('--package',help='ready firmware .pkg; omitted selects the bundled firmware catalog')
    install.add_argument('--known-hosts')
    install.add_argument('--identity')
    install.add_argument('--state-dir',help='local private backups, recovery and transaction state')
    install.add_argument('--board-id',help='expected compatibility fingerprint printed by a previous plan')
    install.add_argument('--apply',action='store_true')
    install.add_argument('--bootstrap',choices=['ssh','uart'],default='ssh')
    install.add_argument('--port',help='stable USB-UART by-id device')
    install.add_argument('--prefix',type=int,default=24,help='RAM-installer IPv4 subnet prefix')
    install.add_argument('--admin-password-env',help='environment variable for SDR administrator password; otherwise generate private per-install credentials')
    install.add_argument('--stock-password-env',help='environment variable containing factory console password; never logged or saved')
    install.add_argument('--reboot-from-ssh',action='store_true',help='request reboot over existing authenticated SSH before UART bootstrap')
    for command in ['detect','inspect','backup','build','customize','flash','verify','recover','logs','menu']:
        c=sub.add_parser(command)
        c.add_argument('--profile')
        if command in {'detect','inspect','backup','flash','verify','recover'}:
            c.add_argument('--target','--host');c.add_argument('--known-hosts');c.add_argument('--identity')
        if command in {'backup','build','customize','inspect','recover'}:c.add_argument('--output')
        if command in {'flash','verify'}:c.add_argument('--package')
        if command in {'flash','recover'}:
            c.add_argument('--apply',action='store_true');c.add_argument('--backup-dir');c.add_argument('--log');c.add_argument('--reboot',action='store_true')
        if command=='backup':
            c.add_argument('--raw',action='store_true');c.add_argument('--sd',help='explicit inspected /dev/mmcblkN');c.add_argument('--audit-tool')
        if command in {'build','customize'}:
            c.add_argument('--variant',choices=['linux','sdr'],default='linux');c.add_argument('--components', help='comma-separated build-time components; see docs/STAGE15.md');c.add_argument('--config');c.add_argument('--from-source',action='store_true');c.add_argument('--authorized-key');c.add_argument('--menuconfig',action='store_true')
        if command=='verify':c.add_argument('--http-port',type=int,default=8073)
        if command=='recover':
            c.add_argument('--method',choices=['ssh','uart','sd'],default='ssh');c.add_argument('--backup');c.add_argument('--ram-fit');c.add_argument('--port');c.add_argument('--serverip');c.add_argument('--boot-image')
        if command=='logs':c.add_argument('--directory',default='logs')
    return p

def execute(a):
    cmd=a.command
    if cmd=='install':
        from .installer import install,bootstrap
        pr=profile(a.profile)
        if not a.package:
            from .catalog import ready_package
            a.package=str(ready_package(ROOT,pr.board_id,a.variant))
        state=Path(a.state_dir or ROOT/'build/stage15/install'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
        s=connect(a)
        if a.apply:s.guard_write()
        if a.bootstrap=='uart':
            if not a.apply:raise ValueError('UART bootstrap requires --apply (reboot and volatile RAM provisioning); NAND writes remain transaction-guarded')
            if not a.port:raise ValueError('--port is required for UART bootstrap')
            with tempfile.TemporaryDirectory() as unpacked:
                firmware.unpack(a.package,unpacked);firmware.verify(unpacked,pr)
                state.mkdir(parents=True,exist_ok=True,mode=0o700)
                import shutil
                recovery=state/'recovery.itb';shutil.copyfile(Path(unpacked)/'recovery.itb',recovery)
            existing=s
            def request_reboot():
                try:existing.run('reboot',mutate=True,timeout=10)
                except Exception:pass
            import os
            password=None
            if a.stock_password_env:
                if a.stock_password_env not in os.environ:raise ValueError('stock password environment variable is not set')
                password=os.environ[a.stock_password_env]
            s=bootstrap(a.target,pr,recovery,state,a.port,a.identity,a.prefix,request_reboot if a.reboot_from_ssh else None,password)
        import os
        admin_password=None
        if a.admin_password_env:
            if a.admin_password_env not in os.environ:raise ValueError('admin password environment variable is not set')
            admin_password=os.environ[a.admin_password_env]
        print(json.dumps(install(s,pr,a.package,variant=a.variant,state=state,apply=a.apply,board_id=a.board_id,audit_tool=audit_tool() if a.apply else None,components=a.components,config=a.config,admin_password=admin_password),indent=2));return 0
    if cmd=='menu':return menu()
    if cmd=='logs':
        for p in sorted(Path(a.directory).glob('*.jsonl'))[-20:]:print(p)
        return 0
    pr=profile(a.profile)
    if cmd in {'detect','inspect'}:
        if not a.target:
            print(json.dumps({'profiles':[p.stem for p in (Path(__file__).parent/'data').glob('antminer*.json')],'uart':[str(p) for p in Path('/dev/serial/by-id').glob('*')],'pcb_revision_identified':False},indent=2));return 0
        data=inspect(connect(a))
        if a.profile:qualify(pr,data);data['explicit_profile_verified']=pr.board_id
        if getattr(a,'output',None):Path(a.output).write_text(json.dumps(data,indent=2)+'\n')
        print(json.dumps(data,indent=2));return 0
    if cmd in {'build','customize'} and a.components:
        from .configuration import select
        cfg=Path(a.config) if a.config else ROOT/'buildroot/external/configs'/pr.data['builder']['defconfig'].format(variant=a.variant)
        saved=ROOT/'configs'/f'{pr.board_id}-{a.variant}-components.config'
        a.config=str(select(cfg,saved,a.components))
    if cmd=='customize':
        output=Path(a.output or ('configs/'+pr.board_id+'-'+a.variant+'.config'));output.parent.mkdir(parents=True,exist_ok=True)
        cfg=ROOT/'buildroot/external/configs'/pr.data['builder']['defconfig'].format(variant=a.variant)
        if a.config:cfg=Path(a.config)
        if a.menuconfig:
            out=ROOT/'build/stage14/menuconfig'/pr.board_id/a.variant;out.mkdir(parents=True,exist_ok=True)
            import shutil;shutil.copyfile(cfg,out/'.config')
            base=['make','-C',str(ROOT/'buildroot/upstream'),f'O={out}',f'BR2_EXTERNAL={ROOT/"buildroot/external"}']
            subprocess.run(base+['olddefconfig'],check=True);subprocess.run(base+['menuconfig'],check=True);cfg=out/'.config'
        import shutil;shutil.copyfile(cfg,output);print(output);return 0
    if cmd=='build':
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        result=builder.build(pr,a.variant,a.output or ROOT/'build/stage14'/f'{pr.board_id}-{a.variant}-{stamp}',config=a.config,reuse=not a.from_source,authorized_key=a.authorized_key)
        print(result);return 0
    if cmd=='backup':
        out=a.output or ROOT/'backups/stage14'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        data=backup.acquire(connect(a),pr,out,raw=a.raw,audit_tool=a.audit_tool or (audit_tool() if '192.168.1.53' not in a.target else None),sd=a.sd)
        print(json.dumps({'output':str(out),'whole_nand_covered':data['whole_nand_covered'],'files':len(data['files'])},indent=2));return 0
    if cmd=='verify' and a.target:
        s=connect(a);data=inspect(s);qualify(pr,data)
        data['installation']=json.loads(s.run('cat /etc/zynqflash/installation.json'))
        if data['root_type']!='ubifs':raise ValueError('runtime root is not NAND UBIFS')
        if data['installation']['profile']!=pr.board_id:raise ValueError('runtime installation profile mismatch')
        if data['installation']['variant']=='sdr':
            role=s.run('if [ -s /etc/websdr/active-profile ]; then cat /etc/websdr/active-profile; else echo sdr; fi').strip()
            data['active_profile']=role
            if role=='diagnostic':
                s.run('for f in /proc/[0-9]*/comm; do IFS= read -r n < "$f" 2>/dev/null || continue; [ "$n" != websdr.bin ] || exit 1; done')
                data['diagnostic_websdr_stopped']=True
            elif role=='sdr':
                from .verification import web_services
                data['web']=web_services(s.host,a.http_port)
            else:raise ValueError('unknown active SDR profile: '+role)
        elif data['installation']['variant']=='linux':
            s.run('test ! -e /usr/bin/websdr.bin')
            data['linux_no_sdr_binary']=True
        print(json.dumps(data,indent=2));return 0
    if cmd=='recover':
        from .recovery import recover
        return recover(a,pr,connect(a) if a.method=='ssh' else None)
    if cmd in {'flash','verify'}:
        if not a.package:raise ValueError('--package is required')
        with tempfile.TemporaryDirectory(prefix='zynqflash-package-') as tmp:
            d=Path(a.package) if Path(a.package).is_dir() else firmware.unpack(a.package,Path(tmp)/'package')
            if not a.profile:pr=profile(json.loads((d/'manifest.json').read_text())['board_profile'])
            data=firmware.verify(d,pr)
            if cmd=='verify':print(json.dumps(data,indent=2));return 0
            result=flash(connect(a),pr,d,apply=a.apply,backup_dir=a.backup_dir or ROOT/'backups/stage14'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'),log=a.log,audit_tool=audit_tool() if a.apply else None)
            print(json.dumps(result,indent=2))
            if a.apply and a.reboot:connect(a).run('sync; reboot',mutate=True,check=False)
        return 0
    raise ValueError('unknown command')

def menu():
    labels=['Detect board','Inspect hardware','Backup NAND / SD','Build Linux','Build SDR Receiver','Customize Buildroot','Flash NAND','Verify installation','Recover board','View logs','Exit']
    commands=['detect','inspect','backup','build','build','customize','flash','verify','recover','logs']
    state={'target':'','profile':'antminer-s9-xc7010-v1.3','known_hosts':''}
    def ask(label,default=''):
        value=input(label+(f' [{default}]' if default else '')+': ').strip()
        return value or default
    def board():
        profiles=sorted(p.stem for p in (Path(__file__).parent/'data').glob('antminer*.json'))
        for i,p in enumerate(profiles,1):print(f'  {i}. {p}')
        default=str(profiles.index(state['profile'])+1)
        answer=ask('Hardware profile number',default)
        if not answer.isdigit() or not 1<=int(answer)<=len(profiles):raise ValueError('invalid profile selection')
        state['profile']=profiles[int(answer)-1]
        return ['--profile',state['profile']]
    def connection(required=True):
        state['target']=ask('SSH target',state['target'])
        if required and not state['target']:raise ValueError('SSH target is required')
        if not state['target']:return []
        state['known_hosts']=ask('Verified known_hosts file (blank uses SSH default)',state['known_hosts'])
        args=['--target',state['target']]
        if state['known_hosts']:args+=['--known-hosts',state['known_hosts']]
        return args
    print('ZynqFlash '+__version__)
    print('Enter i for guided Linux / SDR installation; numbered items are expert tools.')
    while True:
        for i,label in enumerate(labels,1):print(f'{i}. {label}')
        try:
            selection=ask('Select')
            if selection.lower() in {'i','install'}:
                from .installer import guided_install
                guided_install();continue
            choice=int(selection)
            if choice==11:return 0
            if not 1<=choice<=10:continue
            command=commands[choice-1];args=[command]
            if command=='logs':
                logs=sorted(Path('logs').glob('*.jsonl'))[-20:]
                for i,p in enumerate(logs,1):print(f'{i}. {p}')
                if logs:
                    n=ask('Log number (blank returns)')
                    if n.isdigit() and 1<=int(n)<=len(logs):print('\n'.join(logs[int(n)-1].read_text().splitlines()[-50:]))
                continue
            if command=='detect':args+=connection(False)
            else:args+=board()
            if command in {'inspect','backup','verify','flash'}:args+=connection()
            if command in {'build','customize'}:
                variant=('linux' if choice==4 else 'sdr') if command=='build' else ask('Variant linux/sdr','linux')
                args+=['--variant',variant]
                cfg=ask('Saved Buildroot config (blank uses default)')
                if cfg:args+=['--config',cfg]
                if command=='customize':args+=['--menuconfig']
                elif ask('Use existing verified build cache? y/n','y').lower()=='n':args+=['--from-source']
            if command in {'build','backup','customize','inspect'}:
                out=ask('Output path (blank uses default)')
                if out:args+=['--output',out]
            if command=='backup':
                sd=ask('SD whole-device path to include (blank: NAND only)')
                if sd:args+=['--sd',sd]
            if command=='flash':
                args+=['--package',ask('Firmware .pkg path')]
                if main(args):continue
                if ask('Apply this plan and reboot? y/n','n').lower()!='y':continue
                args+=['--apply','--reboot']
            if command=='recover':
                method=ask('Recovery method ssh/uart/sd','ssh');args+=['--method',method]
                if method=='ssh':args+=connection()+['--backup',ask('Checked backup directory')]
                elif method=='uart':args+=['--port',ask('Stable UART device path'),'--ram-fit',ask('RAM FIT filename on SD/TFTP')]
                else:args+=['--ram-fit',ask('Local recovery.itb'),'--boot-image',ask('Qualified SD BOOT.BIN'),'--output',ask('New SD staging directory')]
                if method!='sd' and ask('Apply recovery? y/n','n').lower()=='y':args+=['--apply']
            rc=main(args);print('Completed' if rc==0 else f'Failed ({rc})')
        except EOFError:return 0
        except (ValueError,OSError) as e:print('zynqflash: '+str(e))

def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    # Retain legacy local backup/package tooling without enabling old unsafe plans.
    if argv and (argv[0] in {'package','report','uart-audit'} or '--source-dir' in argv or '--engine' in argv or (argv[0]=='verify' and len(argv)>1 and not argv[1].startswith('-'))):
        from .legacy_cli import main as legacy
        return legacy(argv)
    a=parser().parse_args(argv)
    if not a.command:return menu()
    try:return execute(a)
    except (Exception,) as e:
        print('zynqflash: error: '+str(e),file=sys.stderr);return 2
if __name__=='__main__':raise SystemExit(main())
