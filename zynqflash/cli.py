from __future__ import annotations
import argparse
import json
import ipaddress
import re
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
    from .access import load
    saved=load(ROOT,a.target)
    return SSH(a.target,a.known_hosts or saved.get('known_hosts'),a.identity or saved.get('identity'))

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
    p=argparse.ArgumentParser(prog='zynqflash',description='Buildroot installer and profile-driven Zynq platform manager')
    p.add_argument('--version',action='version',version=__version__)
    sub=p.add_subparsers(dest='command')
    install=sub.add_parser('install',help='install Linux or SDR to NAND, including from a stock NAND system')
    install.add_argument('--target',required=True,help='desired IPv4 address for UART installation; SSH also accepts a hostname')
    install.add_argument('--profile',help='explicit profile; omitted selects a unique compatible profile from measured hardware')
    install.add_argument('--variant',choices=['linux','sdr'],required=True)
    install.add_argument('--data-size',default='auto',help='persistent UBIFS volume size: auto, none, or e.g. 48M (default: auto)')
    install.add_argument('--components',help='comma-separated Buildroot components; automatically build missing components when using the catalog')
    install.add_argument('--config',help='saved Buildroot configuration; automatically build a matching catalog-derived package')
    install.add_argument('--package',help='ready firmware .pkg; omitted selects the bundled firmware catalog')
    install.add_argument('--known-hosts')
    install.add_argument('--identity')
    install.add_argument('--state-dir',help='local private backups, recovery and transaction state')
    install.add_argument('--board-id',help='expected compatibility fingerprint printed by a previous plan')
    install.add_argument('--apply',action='store_true')
    install.add_argument('--json',action='store_true',help='one final JSON result on stdout; plan and progress go to stderr')
    install.add_argument('--bootstrap',choices=['auto','ssh','uart'],default='auto')
    install.add_argument('--port',help='stable USB-UART by-id device')
    install.add_argument('--prefix',type=int,default=24,help='RAM-installer IPv4 subnet prefix')
    install.add_argument('--admin-password-env',help='environment variable for SDR administrator password; otherwise generate private per-install credentials')
    install.add_argument('--console-password-env',dest='stock_password_env',help='environment variable with source-system console password for UART bootstrap; never logged or saved')
    install.add_argument('--stock-password-env',dest='stock_password_env',help=argparse.SUPPRESS)
    install.add_argument('--reboot-from-ssh',action='store_true',help='request reboot over existing authenticated SSH before UART bootstrap')
    descriptions={'recover':'restore a checked Linux/SDR snapshot or stage emergency RAM recovery',
                  'backup':'save a checksummed NAND/SD snapshot for archival and recovery',
                  'install':'install Linux or SDR, including from a stock NAND system'}
    for command in ['detect','inspect','backup','build','customize','flash','verify','recover','logs','menu']:
        c=sub.add_parser(command,help=descriptions.get(command))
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
            c.add_argument('--variant',choices=['linux','sdr'],default='linux');c.add_argument('--data-size',default='auto',help='persistent UBIFS volume size: auto, none, or e.g. 48M (default: auto)');c.add_argument('--components', help='Buildroot package groups; see docs/STAGE15.md');c.add_argument('--features',help='Stage 16 feature list, e.g. i2c,spi,gpio,oled-ssd1306,mqtt');c.add_argument('--config');c.add_argument('--from-source',action='store_true');c.add_argument('--authorized-key');c.add_argument('--menuconfig',action='store_true')
            c.add_argument('--sdr-bitstream', help='eRadioSDR v0911 design_1_wrapper.bit for V1.3 SDR NAND')
            c.add_argument('--resume', action='store_true', help='resume Buildroot compilation in the existing output directory')
        if command=='verify':c.add_argument('--http-port',type=int,default=8073)
        if command=='recover':
            c.add_argument('--package',help='ready package supplying the RAM installer; omitted uses the catalog')
            c.add_argument('--uart-source',choices=['ymodem','sd','tftp'],default='ymodem')
            c.add_argument('--state-dir');c.add_argument('--console-password-env',dest='stock_password_env',help='source-system console password for RAM bootstrap; never logged or saved');c.add_argument('--stock-password-env',dest='stock_password_env',help=argparse.SUPPRESS);c.add_argument('--prefix',type=int,default=24)
            c.add_argument('--method',choices=['ssh','uart','sd'],default='ssh',help='restore a Linux/SDR snapshot or stage RAM recovery');c.add_argument('--backup',help='checked ZynqFlash Linux/SDR snapshot');c.add_argument('--ram-fit',help='ZynqFlash RAM recovery FIT');c.add_argument('--port');c.add_argument('--serverip');c.add_argument('--boot-image')
        if command=='logs':c.add_argument('--directory',default='logs')
    configure=sub.add_parser('configure',help='generate a board-aware Buildroot and hardware configuration')
    configure.add_argument('--profile',default='antminer-s9-xc7010-v1.3')
    configure.add_argument('--variant',choices=['linux','sdr'],default='linux')
    configure.add_argument('--features',help='comma-separated platform features; omitted prompts interactively')
    configure.add_argument('--output',help='configuration output directory')
    hardware=sub.add_parser('hardware',help='list platform modules or inspect available Linux device nodes')
    hardware.add_argument('--list',action='store_true',help='list declared modules and their validation state')
    hardware.add_argument('--status',action='store_true',help='read-only inventory of current device nodes')
    hardware.add_argument('--root',default='/',help='alternate sysfs/dev root for tests')
    hardware.add_argument('--profile',default='antminer-s9-xc7010-v1.3',help='board resource policy for local peripheral actions')
    hardware.add_argument('--gpio-read',type=int,help='read a GPIO offset (requires an enabled board-policy entry)')
    hardware.add_argument('--gpio-write',help='set GPIO as OFFSET=0|1 (requires an enabled output policy)')
    hardware.add_argument('--i2c-read',help='read BUS:ADDRESS:REGISTER[:LENGTH]')
    hardware.add_argument('--i2c-write',help='write BUS:ADDRESS:REGISTER:HEXDATA')
    hardware.add_argument('--spi-transfer',help='transfer HEXDATA to an explicit spidev node')
    hardware.add_argument('--device',help='device node for --spi-transfer')
    hardware.add_argument('--mock',action='store_true',help='use in-memory mock hardware; performs no physical I/O')
    fpga=sub.add_parser('fpga',help='list FPGA profiles or validate a bitstream manifest')
    fpga.add_argument('--list',action='store_true',help='list available FPGA profile records')
    fpga.add_argument('--profile',help='FPGA profile id to validate')
    fpga.add_argument('--board',default='antminer-s9-xc7010-v1.3',help='board profile id')
    fpga.add_argument('--bitstream',help='local bitstream path')
    fpga.add_argument('--manifest',help='JSON manifest with profile SHA256')
    fpga.add_argument('--register',action='store_true',help='register a local bitstream SHA256 manifest without loading it')
    fpga.add_argument('--apply',action='store_true',help='perform a qualified FPGA Manager load (all current profiles refuse)')
    radio=sub.add_parser('radio',help='safe future HF transceiver API; TX is disabled')
    radio.add_argument('--frequency-hz',type=int)
    radio.add_argument('--mode',choices=['USB','LSB','CW','AM','FM'])
    radio.add_argument('--ptt',choices=['on','off'])
    storage=sub.add_parser('storage',help='show profile-specific NAND map and calculated UBIFS volume sizes')
    storage.add_argument('--profile',default='antminer-s9-xc7010-v1.3')
    storage.add_argument('--data-size',default='auto',help='auto, none, or size such as 48M')
    storage.add_argument('--rootfs-image',help='measured rootfs.ubifs image used to reserve update headroom')
    network=sub.add_parser('network',help='inspect or configure DHCP/static networking with a timed rollback')
    net_sub=network.add_subparsers(dest='network_command',required=True)
    net_show=net_sub.add_parser('show',help='show live IPv4, route, DNS and persisted configuration')
    net_show.add_argument('--target',required=True);net_show.add_argument('--known-hosts');net_show.add_argument('--identity')
    net_check=net_sub.add_parser('check',help='check SSH, WebSDR and target network state')
    net_check.add_argument('--target',required=True);net_check.add_argument('--known-hosts');net_check.add_argument('--identity');net_check.add_argument('--http-port',type=int,default=8073)
    net_set=net_sub.add_parser('set',help='prepare a DHCP or static configuration; --apply requires the stable recovery UART')
    net_set.add_argument('--target',required=True);net_set.add_argument('--known-hosts');net_set.add_argument('--identity')
    net_set.add_argument('--mode',choices=['dhcp','static'],required=True);net_set.add_argument('--address');net_set.add_argument('--prefix',type=int);net_set.add_argument('--gateway');net_set.add_argument('--dns',help='comma-separated IPv4 resolvers');net_set.add_argument('--hostname',default='zynqflash');net_set.add_argument('--uart-port',default='/dev/serial/by-id/usb-FTDI_FT232R_USB_UART_A5069RR4-if00-port0');net_set.add_argument('--rollback-seconds',type=int,default=150);net_set.add_argument('--apply',action='store_true')
    net_confirm=net_sub.add_parser('confirm',help='confirm a pending network change after connecting to the new target address')
    net_confirm.add_argument('--target',required=True);net_confirm.add_argument('--transaction',required=True);net_confirm.add_argument('--known-hosts');net_confirm.add_argument('--identity');net_confirm.add_argument('--apply',action='store_true')
    net_rollback=net_sub.add_parser('rollback',help='immediately restore a pending network transaction')
    net_rollback.add_argument('--target',required=True);net_rollback.add_argument('--transaction',required=True);net_rollback.add_argument('--known-hosts');net_rollback.add_argument('--identity');net_rollback.add_argument('--apply',action='store_true')
    sdr=sub.add_parser('sdr',help='diagnose the original hardware IQ path or select an explicit source mode')
    sdr_sub=sdr.add_subparsers(dest='sdr_command',required=True)
    diag=sdr_sub.add_parser('diagnose',help='read-only hardware SDR readiness and IQ-path diagnostics')
    diag.add_argument('--target',required=True);diag.add_argument('--profile',default='antminer-s9-xc7010-v1.3');diag.add_argument('--known-hosts');diag.add_argument('--identity')
    mode=sdr_sub.add_parser('mode',help='select hardware (default) or explicitly compiled synthetic test source')
    mode.add_argument('--target',required=True);mode.add_argument('--profile',default='antminer-s9-xc7010-v1.3');mode.add_argument('--known-hosts');mode.add_argument('--identity');mode.add_argument('--mode',choices=['hardware','test'],required=True);mode.add_argument('--apply',action='store_true')
    return p

def execute(a):
    cmd=a.command
    if cmd=='storage':
        from .storage import make_layout
        pr=profile(a.profile)
        candidates=[]
        if a.rootfs_image:candidates=[Path(a.rootfs_image)]
        else:
            for variant in ('linux','sdr'):
                p=ROOT/'build/stage14'/('v13-linux-current' if pr.board_id.endswith('v1.3') and variant=='linux' else 'v13-sdr' if pr.board_id.endswith('v1.3') else ('v12-linux-current' if variant=='linux' else 'v12-sdr'))/'package'/'rootfs.ubifs'
                if p.is_file():candidates.append(p)
        sizes=[p.stat().st_size for p in candidates if p.is_file()]
        image_bytes=max(sizes,default=0)
        layout=make_layout(pr,a.data_size,image_bytes)
        result={'profile':pr.board_id,'status':'V1.2 read-only; V1.3 writable only with explicit install','nand_geometry':pr.nand['geometry'],'mtd_partitions':pr.nand['partitions'],'rootfs_image_bytes_used_for_calculation':image_bytes,'storage_layout':layout}
        print(json.dumps(result,indent=2));return 0
    if cmd=='sdr':
        from .sdr import diagnose
        ssh=connect(a)
        pr=profile(a.profile)
        if a.sdr_command=='diagnose':
            print(json.dumps(diagnose(ssh,pr),indent=2));return 0
        plan={'target':a.target,'profile':pr.board_id,'source_mode':a.mode,'apply':a.apply,'effect':'persist mode in /data and restart WebSDR' if a.apply else 'no changes; add --apply to persist'}
        if not a.apply:
            print(json.dumps(plan,indent=2));return 0
        ssh.guard_write()
        if a.mode=='test':
            marker=ssh.run('test -f /usr/share/zynqflash/websdr-test-source && echo available || echo unavailable').strip()
            if marker!='available':raise ValueError('test source is not explicitly compiled into this firmware')
        script="set -eu; mkdir -p /data/config/zynqflash; printf '%s\\n' "+shlex.quote(a.mode)+" >/data/config/zynqflash/sdr-source.tmp; mv /data/config/zynqflash/sdr-source.tmp /data/config/zynqflash/sdr-source; /etc/init.d/S98websdr restart"
        ssh.run(script,mutate=True)
        plan['status']='source mode persisted and WebSDR restart requested'
        print(json.dumps(plan,indent=2));return 0
    if cmd=='network':
        from . import network as net
        ssh=connect(a)
        if a.network_command in {'show','check'}:
            raw=net.remote_state(ssh)
            if a.network_command=='check':
                http=ssh.run('wget -q -T 3 -O /dev/null http://127.0.0.1:'+str(a.http_port)+'/ && echo up || echo down').strip()
                raw += '\nWEBSDR_HTTP='+http+'\n'
            print(json.dumps({'target':a.target,'network_report':net.report_state(raw)},indent=2));return 0
        if a.network_command=='set':
            config=net.validate_config(a.mode,a.hostname,a.address,a.prefix,a.gateway,a.dns)
            current=net.remote_state(ssh)
            mac_match=re.search(r'^MAC=(\S+)',current,re.M)
            if not mac_match:raise ValueError('could not read the target Ethernet MAC; network change refused')
            uart=net.check_uart(a.uart_port) if a.apply else {'required_for_apply':True,'path':a.uart_port}
            result={'target':a.target,'configuration':config,'recovery':uart,'rollback_seconds':a.rollback_seconds,'apply':a.apply}
            if not a.apply:
                result['status']='plan only; no target changes sent'
                print(json.dumps(result,indent=2));return 0
            ssh.guard_write()
            if a.mode=='static':
                old_subnet=net.host_subnet_for(a.target)
                new_ip=ipaddress.IPv4Address(config['address'])
                if new_ip not in old_subnet:raise ValueError(f'static address must remain on the reachable host subnet {old_subnet}; UART is recovery only')
            script=ROOT/'buildroot/external/board/zynqflash/overlay/etc/init.d/S39network-config'
            ssh.upload(script,'/tmp/S39network-config-stage17')
            ssh.run('install -m 0755 /tmp/S39network-config-stage17 /etc/init.d/S39network-config; rm -f /tmp/S39network-config-stage17',mutate=True)
            tx=__import__('secrets').token_hex(8)
            net.stage_remote(ssh,config,tx,a.rollback_seconds)
            result['transaction']=tx
            result['status']='configuration staged; automatic rollback is armed; locating the same board by MAC and pinned SSH host key'
            try:
                new_target,new_ssh,temp_hosts,state=net.discover_by_mac(a.target,mac_match.group(1),ssh.known_hosts,ssh.identity,timeout=min(a.rollback_seconds-15,90))
                summary=net.report_state(state)
                if summary['ipv4']!=new_target:
                    raise ValueError('SSH target address differs from the board IPv4 address; automatic rollback remains armed')
                if config['mode']=='dhcp' and not summary['default_route']:
                    raise ValueError('DHCP lease has no default gateway; automatic rollback remains armed')
                if config['mode']=='dhcp' and not summary['dns_servers']:
                    raise ValueError('DHCP lease has no DNS servers; automatic rollback remains armed')
                if config['mode']=='dhcp' and not summary['udhcpc_pid']:
                    raise ValueError('DHCP address is present but udhcpc is not running; automatic rollback remains armed')
                summary['websdr_http']=new_ssh.run('wget -q -T 3 -O /dev/null http://127.0.0.1:8073/ && echo up || echo down').strip()
                net.confirm_remote(new_ssh,tx)
                key_lines=net.pinned_keys(a.target,ssh.known_hosts)
                net.remember_new_address(ROOT,a.target,new_target,ssh,ssh.identity,ssh.known_hosts,key_lines)
                result.update({'status':'network change confirmed over the new address','new_target':new_target,'live':summary,'rollback':'disarmed'})
                temp_hosts.unlink(missing_ok=True)
            except Exception as exc:
                result['status']='not confirmed; automatic rollback remains armed'
                result['error']=str(exc)
                print(json.dumps(result,indent=2));return 2
            print(json.dumps(result,indent=2));return 0
        if a.network_command=='confirm':
            if not a.apply:raise ValueError('network confirmation requires explicit --apply')
            ssh.guard_write();print(net.confirm_remote(ssh,a.transaction));return 0
        if a.network_command=='rollback':
            if not a.apply:raise ValueError('network rollback requires explicit --apply')
            ssh.guard_write();print(net.rollback_remote(ssh,a.transaction));return 0
    if cmd=='install':
        from .installer import run_install
        if a.json:
            from contextlib import redirect_stdout
            with redirect_stdout(sys.stderr):result=run_install(a,ROOT)
        else:result=run_install(a,ROOT)
        print(json.dumps(result,indent=2));return 0
    if cmd=='menu':return menu()
    if cmd=='hardware':
        from .platform.registry import describe
        from .platform.inventory import inventory
        if a.status:
            print(json.dumps(inventory(a.root),indent=2));return 0
        actions=[a.gpio_read is not None,a.gpio_write is not None,a.i2c_read is not None,a.i2c_write is not None,a.spi_transfer is not None]
        if not any(actions):
            print(json.dumps({'modules':describe()},indent=2));return 0
        if sum(actions)>1:raise ValueError('choose only one peripheral action per command')
        from .platform.actions import run_action
        print(json.dumps(run_action(a),indent=2));return 0
    if cmd=='fpga':
        from .platform.fpga import catalog,register_bitstream,validate_bitstream
        if not a.profile:
            print(json.dumps(catalog(),indent=2));return 0
        if a.register:
            if not a.bitstream:raise ValueError('--register requires --bitstream')
            print(json.dumps(register_bitstream(ROOT,a.profile,a.board,a.bitstream),indent=2));return 0
        if not a.bitstream or not a.manifest:raise ValueError('--profile validation requires --bitstream and --manifest')
        result=validate_bitstream(a.profile,a.board,a.bitstream,json.loads(Path(a.manifest).read_text()))
        if a.apply:raise ValueError('FPGA Manager loading is not enabled for any currently qualified profile')
        print(json.dumps(result,indent=2));return 0
    if cmd=='configure':
        from .platform.configure import configure
        selected=a.features
        if selected is None:
            selected=input('Features (comma-separated, blank for core only): ').strip()
        output=Path(a.output) if a.output else ROOT/'configs/stage16'/f'{a.profile}-{a.variant}'
        result=configure(ROOT,a.profile,a.variant,selected,output)
        print(json.dumps({'output':str(output),'configuration':result},indent=2));return 0
    if cmd=='radio':
        from .platform.transceiver import TransceiverController
        controller=TransceiverController()
        if a.frequency_hz is not None:controller.set_frequency(a.frequency_hz)
        if a.mode:controller.set_mode(a.mode)
        if a.ptt:
            try:controller.request_tx(a.ptt=='on')
            except RuntimeError:
                print(json.dumps(controller.state.__dict__,indent=2));raise
        print(json.dumps(controller.state.__dict__,indent=2));return 0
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
    if cmd=='build' and a.features:
        from .platform.configure import configure
        feature_dir=ROOT/'configs/stage16'/f'{pr.board_id}-{a.variant}'
        configure(ROOT,pr.board_id,a.variant,a.features,feature_dir)
        a.config=str(feature_dir/'buildroot.config')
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
        result=builder.build(pr,a.variant,a.output or ROOT/'build/stage14'/f'{pr.board_id}-{a.variant}-{stamp}',config=a.config,reuse=not a.from_source,authorized_key=a.authorized_key,data_size=getattr(a,'data_size','auto'),sdr_bitstream=a.sdr_bitstream,resume=a.resume)
        if a.features:
            from .manifest import sha256_file
            package=Path(result).parent/'package'
            feature_dir=ROOT/'configs/stage16'/f'{pr.board_id}-{a.variant}'
            for source,name in [(feature_dir/'platform.json','stage16-platform.json'),
                                (feature_dir/'system.dts.fragment','system.dts.fragment'),
                                (feature_dir/'rootfs-overlay/etc/zynqplatform/hardware-policy.json','hardware-policy.json')]:
                if source.is_file():subprocess.run(['cp',str(source),str(package/name)],check=True)
            metadata=firmware.verify(package,pr)
            provenance=metadata.get('provenance',{})
            provenance['stage16_platform_sha256']=sha256_file(package/'stage16-platform.json')
            provenance['stage16_hardware_policy_sha256']=sha256_file(package/'hardware-policy.json')
            firmware.seal(package,pr,a.variant,provenance)
            firmware.verify(package,pr)
            firmware.archive(package,result)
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
        if data['installation'].get('data_enabled'):
            data['data_storage']=s.run("set -e; grep ' /data ubifs ' /proc/mounts; ubinfo -d 0 -N data; df -k /data")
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
    labels=['Detect board','Inspect hardware','Back up NAND / SD','Build Linux','Build SDR Receiver','Customize Buildroot','Install / flash Linux or SDR','Verify installation','Recover Linux / SDR or boot RAM','View logs','View NAND storage layout','Configure network (DHCP / static)','Exit']
    commands=['detect','inspect','backup','build','build','customize','flash','verify','recover','logs','storage','network']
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
            if choice==13:return 0
            if not 1<=choice<=12:continue
            command=commands[choice-1];args=[command]
            if command=='network':
                action=ask('Network action show/check/set','show').lower()
                if action=='show':args+=['show']+connection()
                elif action=='check':args+=['check']+connection()
                elif action=='set':
                    args+=['set']+connection()
                    mode=ask('Mode dhcp/static','dhcp').lower();args+=['--mode',mode]
                    if mode=='static':
                        args+=['--address',ask('IPv4 address'), '--prefix',ask('Prefix length','24')]
                        gateway=ask('Gateway (blank: none)')
                        if gateway:args+=['--gateway',gateway]
                        dns=ask('DNS IPv4 addresses, comma-separated (blank: none)')
                        if dns:args+=['--dns',dns]
                    args+=['--hostname',ask('Hostname','zynqflash')]
                    if ask('Apply with stable UART recovery available? y/n','n').lower()!='y':continue
                    args+=['--apply']
                else:continue
                rc=main(args);print('Completed' if rc==0 else f'Failed ({rc})');continue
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
                if command=='build':args+=['--data-size',ask('Persistent /data size (auto, none, or e.g. 48M)','auto')]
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
            if command=='storage':args+=['--data-size',ask('Calculate size for auto, none, or e.g. 48M','auto')]
            if command=='flash':
                args+=['--package',ask('Firmware .pkg path')]
                if main(args):continue
                if ask('Apply this plan and reboot? y/n','n').lower()!='y':continue
                args+=['--apply','--reboot']
            if command=='recover':
                method=ask('Linux/SDR recovery path ssh/uart/sd','ssh');args+=['--method',method]
                if method=='ssh':args+=connection()+['--backup',ask('Checked ZynqFlash Linux/SDR snapshot directory')]
                elif method=='uart':
                    args+=['--target',ask('Desired RAM installer IPv4 address',state['target'])]
                    port=ask('Stable UART device path (blank auto-selects one adapter)')
                    if port:args+=['--port',port]
                    image=ask('Local recovery FIT (blank selects the bundled kit)')
                    if image:args+=['--ram-fit',image]
                    saved=ask('Checked ZynqFlash Linux/SDR snapshot to restore (blank boots RAM only)')
                    if saved:args+=['--backup',saved]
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
