"""Buildroot-configured root filesystems and profile-specific NAND artifacts."""
from __future__ import annotations
import json
import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path
from . import firmware, __version__
from .manifest import sha256_file
from .storage import make_layout,parse_data_size

from .workspace import workspace
ROOT=workspace()
os.environ['PATH']=str(ROOT/'build/host-tools/bin')+os.pathsep+os.environ['PATH']
def run(*args,**kw): subprocess.run(list(map(str,args)),check=True,**kw)

def apply_sdrdma_device_tree(profile, dtb):
    spec=profile.data.get('sdrdma')
    if not spec:raise ValueError(f'{profile.board_id} has no qualified SDRDMA Device Tree profile')
    node='/openzynqsdr';memory=spec['reserved_memory_path']
    compatible=subprocess.check_output(['fdtget','-t','s',dtb,node,'compatible'],text=True).strip().split('\0')[0]
    if compatible!=spec['compatible']:raise ValueError('cached Device Tree openzynqsdr compatible differs from selected board profile')
    reg=subprocess.check_output(['fdtget','-t','x',dtb,memory,'reg'],text=True).split()
    actual=[int(value,16) for value in reg]
    if actual!=[spec['reserved_base_bytes'],spec['reserved_size_bytes']]:raise ValueError('cached Device Tree SDR reserved-memory geometry differs from selected board profile')
    irq_cells=subprocess.check_output(['fdtget','-t','x',dtb,node,'interrupts'],text=True).split()
    irq_values=[int(value,16) for value in irq_cells]
    if len(irq_values)!=9 or irq_values[::3]!=[0]*3 or [32+irq_values[i] for i in (1,4,7)]!=spec['gic_hwirqs']:
        raise ValueError('cached Device Tree SDR IRQ mapping differs from selected board profile')
    phandle=subprocess.check_output(['fdtget','-t','x',dtb,memory,'phandle'],text=True).strip()
    run('fdtput','-t','x',dtb,node,'memory-region',phandle)
    run('fdtput','-t','s',dtb,node,'interrupt-names','rx','wf0','wf1')
    bound=subprocess.check_output(['fdtget','-t','x',dtb,node,'memory-region'],text=True).strip()
    if bound.lower()!=phandle.lower():raise ValueError('failed to bind SDRDMA reserved-memory phandle into Device Tree')

def configure_rootfs_console(tree, overlay):
    for name in ('zynqflash-serial-root','zynqflash-ssh-key'):
        relative=Path('usr/bin')/name
        (tree/relative).write_text((overlay/relative).read_text(), newline='\n')
        (tree/relative).chmod(0o755)
    inittab=tree/'etc/inittab'
    text,count=re.subn(r'(?m)^ttyPS0::respawn:.*$',
                       'ttyPS0::respawn:/usr/bin/zynqflash-serial-root',inittab.read_text())
    if count != 1:
        raise ValueError('Expected one controlling UART entry in inittab')
    inittab.write_text(text, newline='\n')
    shadow=tree/'etc/shadow'
    shadow.write_text(re.sub(r'(?m)^root::','root:*:',shadow.read_text()), newline='\n')


def configure_rootfs_network(tree, overlay):
    tree=Path(tree);overlay=Path(overlay)
    init=tree/'etc/init.d/S39network-config';init.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(overlay/'etc/init.d/S39network-config',init);init.chmod(0o755)
    (tree/'etc/hostname').write_text('zynqflash\n')
    interfaces=tree/'etc/network/interfaces';interfaces.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(overlay/'etc/network/interfaces',interfaces)

def install_sdrdma_module(tree, module_out, init_script):
    tree=Path(tree);module_out=Path(module_out)
    release=(module_out/'kernelrelease').read_text().strip()
    if not release or '/' in release:raise ValueError('invalid generated SDRDMA kernel release')
    module_dir=tree/'lib/modules'/release/'extra';module_dir.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(module_out/'sdrdma_safe.ko',module_dir/'sdrdma_safe.ko')
    init=tree/'etc/init.d/S96sdrdma-safe';init.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(init_script,init);init.chmod(0o755)
def v0911_manager_payload(bitstream):
    data = Path(bitstream).read_bytes()
    if hashlib.sha256(data).hexdigest() != '559ce4cf4ead1ab4ef3eb51d385d1737af0d5c3e9b7f237b2ab7c5cfb7797436':
        raise ValueError('expected the standalone design_1_wrapper.bit from eRadioSDR v0911')
    # Strip the .bit container header and retain the bus-width detection
    # preamble, as U-Boot's fpga loadb does on the original v0911 SD image.
    payload = bytearray(data[112:])
    for index in range(0, len(payload), 4):
        payload[index:index + 4] = payload[index:index + 4][::-1]
    if hashlib.sha256(payload).hexdigest() != '40199027113760db613fbea92f77fa93a31519f738df2f99c9009ca6407dee3c':
        raise ValueError('converted v0911 FPGA Manager payload does not match the audited image')
    return payload


def configure_v0911_fabric_clock(dtb):
    # The working vendor SD boot provides this PS reference to the fabric.
    # The ADC sample clock is generated separately inside the loaded design.
    provider = subprocess.check_output(
        ['fdtget', '-t', 's', dtb, '/__symbols__', 'clkc'], text=True
    ).strip()
    phandle = subprocess.check_output(
        ['fdtget', '-t', 'x', dtb, provider, 'phandle'], text=True
    ).strip()
    clock_names = subprocess.check_output(
        ['fdtget', '-t', 's', dtb, provider, 'clock-output-names'], text=True
    ).split()
    run('fdtput', '-t', 'x', dtb, provider, 'assigned-clocks', phandle, f'{clock_names.index("fclk1"):x}')
    run('fdtput', '-t', 'u', dtb, provider, 'assigned-clock-rates', 62_500_000)


def build(profile, variant, output, *, config=None, reuse=True, authorized_key=None, data_size='auto',
          sdr_bitstream=None, resume=False, prebuilt=None, boot_reference=None):
    payload = None
    if sdr_bitstream is not None:
        if variant != 'sdr' or profile.board_id != 'antminer-s9-xc7010-v1.3':
            raise ValueError('v0911 FPGA packaging requires the V1.3 SDR variant')
        payload = v0911_manager_payload(sdr_bitstream)
        # Previously built WebSDR binaries do not recognize the v0911 clock profile.
        reuse = False
    output=Path(output).resolve()
    tree=output/'target'; package=output/'package'
    if resume:
        if config or tree.exists() or not (output/'buildroot/.config').is_file() or not package.is_dir() or any(package.iterdir()):
            raise ValueError('resume requires an existing Buildroot configuration and an empty package staging directory')
    else:
        output.mkdir(parents=True,exist_ok=False)
        package.mkdir()
    if prebuilt is not None:
        if config or resume or payload is not None:
            raise ValueError('prebuilt packaging requires a finished, matching Buildroot tree')
        brout=Path(prebuilt).resolve()
        source=brout/'target';cfg=brout/'.config'
    elif config or not reuse or resume:
        brout=output/'buildroot'
        cmd=['make','-C',ROOT/'buildroot/upstream',f'O={brout}',f'BR2_EXTERNAL={ROOT/"buildroot/external"}']
        if not resume:
            brout.mkdir()
            if config: shutil.copyfile(config,brout/'.config')
            run(*cmd,'olddefconfig' if config else profile.data['builder']['defconfig'].format(variant=variant))
            patches=ROOT/'buildroot/external/patches'
            if patches.is_dir():
                from .configuration import add_patch_directory
                add_patch_directory(brout/'.config','$(BR2_EXTERNAL_WEBSDR_PATH)/patches')
                run(*cmd,'olddefconfig')
        run(*cmd,'-j'+str(min(8,os.cpu_count() or 2)))
        source=brout/'target';cfg=brout/'.config'
    else:
        brout=ROOT/('build/stage2/ram-output' if variant=='linux' else 'build/stage13/v1.3-buildroot')
        source=brout/'target';cfg=brout/'.config'
    if not source.is_dir(): raise ValueError('missing built root filesystem; use --from-source or --config')
    text=cfg.read_text()
    if variant=='linux' and '\nBR2_PACKAGE_WEBSDR=y' in '\n'+text: raise ValueError('Linux config contains WebSDR; select a clean config')
    if variant=='sdr' and not (source/'usr/bin/websdr.bin').is_file(): raise ValueError('SDR Buildroot lacks eRadioSDR')
    shutil.copytree(source,tree,symlinks=True)
    if payload is not None:
        # The v0911 receiver owns the attenuator GPIOs and their LEDs.
        (tree / 'etc/init.d/S97leds').unlink(missing_ok=True)
        (tree / 'opt/websdr/bin/led-controller').unlink(missing_ok=True)
        firmware_dir = tree / 'lib/firmware/zynqflash'
        firmware_dir.mkdir(parents=True, exist_ok=True)
        (firmware_dir / 'eradiosdr-v0911.bin').write_bytes(payload)
        loader = tree / 'etc/init.d/S95sdr-fpga'
        shutil.copyfile(ROOT / 'buildroot/external/package/sdrdma-safe/S95sdr-fpga', loader)
        loader.chmod(0o755)
        # Cached Buildroot may predate the loader readiness check.
        supervisor = tree / 'etc/init.d/S98websdr'
        shutil.copyfile(ROOT / 'buildroot/external/package/websdr/S98websdr', supervisor)
        supervisor.chmod(0o755)
    # Reused Buildroot artifacts predate DHCP defaults; apply the current
    # persistent network policy to every newly assembled firmware package.
    network_overlay=ROOT/'buildroot/external/board/zynqflash/overlay'
    configure_rootfs_network(tree,network_overlay)
    configure_rootfs_console(tree,network_overlay)
    # Reusable images use checksum-pinned upstream defaults, never owner settings.
    from .sanitize import clean, WEBSDR_ARCHIVE
    admin=clean(tree,sdr_source=ROOT/'buildroot/upstream/dl/websdr'/WEBSDR_ARCHIVE if variant=='sdr' else None,board_id=profile.board_id)
    if admin is not None:
        (package/'admin-defaults.json').write_text(json.dumps(admin,sort_keys=True,indent=2)+'\n')
    if authorized_key:
        key=Path(authorized_key).read_text()
        if 'PRIVATE KEY' in key or not key.startswith(('ssh-ed25519 ','ssh-rsa ','ecdsa-')): raise ValueError('public authorized key required')
        (tree/'root/.ssh/authorized_keys').write_text(key)
        (tree/'root/.ssh/authorized_keys').chmod(0o600)
    (tree/'etc/zynqflash').mkdir(exist_ok=True)
    (tree/'etc/zynqflash/installation.json').write_text(json.dumps({'profile':profile.board_id,'variant':variant,'version':__version__,'data_size':data_size,'data_enabled':parse_data_size(data_size) is not None,'data_mountpoint':'/data'},sort_keys=True)+'\n')
    (tree/'etc/issue').write_text(f'ZynqFlash Buildroot {variant} / {profile.board_id}\n')
    if variant=='linux':
        shutil.rmtree(tree/'etc/websdr',ignore_errors=True)
        for name in ['S97leds','S98websdr','S51hostkey-id']:(tree/'etc/init.d'/name).unlink(missing_ok=True)
    if parse_data_size(data_size) is not None:
        (tree/'etc/init.d/S10data').write_text('''#!/bin/sh
# Persistent UBIFS user data. The data volume is updated independently of rootfs.
case "$1" in start) ;; *) exit 0 ;; esac
[ ! -e /run/zynqflash-state ] || exit 0
mkdir -p /data /var/log /var/cache
if ! grep -q ' /data ubifs ' /proc/mounts; then
    mount -t ubifs ubi0:data /data || { echo "ZynqFlash: /data unavailable" >/dev/console; exit 1; }
fi
mkdir -p /data/config/zynqflash /data/websdr /data/profiles /data/bookmarks /data/apps \\
    /data/hardware /data/radio /data/events
if [ ! -e /data/.zynqflash-data-v1 ]; then
    [ ! -d /etc/websdr ] || cp -a /etc/websdr/. /data/websdr/
    [ ! -d /etc/zynqflash/user ] || cp -a /etc/zynqflash/user/. /data/config/zynqflash/
    : > /data/.zynqflash-data-v1
    sync
fi
if [ -d /etc/websdr ] && [ ! -L /etc/websdr ]; then rm -rf /etc/websdr; fi
if [ ! -e /etc/websdr ]; then ln -s /data/websdr /etc/websdr; fi
if [ -d /etc/zynqflash/user ] && [ ! -L /etc/zynqflash/user ]; then rm -rf /etc/zynqflash/user; fi
if [ ! -e /etc/zynqflash/user ]; then ln -s /data/config/zynqflash /etc/zynqflash/user; fi
mount -t tmpfs -o size=8m,nosuid,nodev tmpfs /var/log || true
mount -t tmpfs -o size=16m,nosuid,nodev tmpfs /var/cache || true
''')
        (tree/'etc/init.d/S10data').chmod(0o755)
        (tree/'etc/fstab').parent.mkdir(parents=True,exist_ok=True)
    # Copy previously built, libc-only MTD utilities. Fresh builds use their own outputs.
    for name in ['nanddump','nandwrite','flash_erase','ubiformat','ubiattach','ubidetach','mtdinfo','ubinfo','ubiupdatevol']:
        if prebuilt is not None:
            if not (tree/'usr/sbin'/name).is_file():
                raise ValueError('missing prebuilt MTD utility '+name)
            continue
        src=brout/'build/mtd-2.3.1'/name
        if not src.is_file():raise ValueError('enable required MTD maintenance utilities in Buildroot: '+name)
        if not src.is_file():raise ValueError('missing built MTD utility '+name)
        shutil.copy2(src,tree/'usr/sbin'/name)
    shutil.copyfile(cfg,package/'buildroot.config')
    b=profile.data['builder'];z=ROOT/b['kernel_cache'];dtb=ROOT/b['dtb_cache']
    shutil.copyfile(z,package/'zImage');shutil.copyfile(dtb,package/'system.dtb')
    from .storage import apply_profile_partitions
    apply_profile_partitions(profile,package/'system.dtb')
    if variant=='sdr':apply_sdrdma_device_tree(profile,package/'system.dtb')
    if payload is not None:
        configure_v0911_fabric_clock(package/'system.dtb')
    modules=z.parent/'modules/lib/modules'
    if modules.is_dir():shutil.copytree(modules,tree/'lib/modules',dirs_exist_ok=True,symlinks=True)
    if variant=='sdr':
        kernel_out=b.get('kernel_build_output')
        if not kernel_out:
            raise ValueError(f'{profile.board_id} has no qualified kernel build tree for the safe SDRDMA module')
        module_out=output/'sdrdma-module'
        run(ROOT/'tools/build_sdrdma_safe.sh',ROOT/kernel_out,module_out)
        init=ROOT/'buildroot/external/package/sdrdma-safe/S96sdrdma-safe'
        install_sdrdma_module(tree,module_out,init)
    install=profile.nand['installation'];idx=install['root_mtd_index']
    bootargs = 'console=ttyPS0,115200'
    if variant == 'sdr':
        # Match the SDR Device Tree and vendor boot's clock policy.
        bootargs += ' clk_ignore_unused earlycon'
    bootargs += f' ubi.mtd={idx} root=ubi0:rootfs rootfstype=ubifs rw rootwait'
    # The selected DT must already describe this revision's independently verified map.
    run('fdtput','-t','s',package/'system.dtb','/chosen','bootargs',bootargs)
    if profile.data['boot']['kernel_format']=='uImage':
        run('mkimage','-A','arm','-O','linux','-T','kernel','-C','none','-a','0x00200000','-e','0x00200000','-n',f'ZynqFlash 0.3 {variant}','-d',package/'zImage',package/'uImage')
    else:
        (tree/'boot').mkdir(exist_ok=True);shutil.copyfile(package/'zImage',tree/'boot/zImage');shutil.copyfile(package/'system.dtb',tree/'boot/websdr.dtb')
        boot=profile.data['boot'];k=hex(boot['kernel_load']);d=hex(boot['dtb_load'])
        script=output/'boot.cmd';script.write_text(f'ubi part {install["root_partition"]}\nubifsmount ubi0:rootfs\nubifsload {k} /boot/zImage\nubifsload {d} /boot/websdr.dtb\nsetenv bootargs {bootargs}\nbootz {k} - {d}\n')
        slot=install['slots']['boot-script']
        if slot.get('preserve_existing'):shutil.copyfile(ROOT/slot['artifact_source'],package/'boot.scr')
        else:run('mkimage','-A','arm','-T','script','-C','none','-n','ZynqFlash NAND boot','-d',script,package/'boot.scr')
    boot_image=Path(boot_reference) if boot_reference is not None else ROOT/b['boot_image_cache']
    if not boot_image.is_file():raise ValueError('missing reference BootGen image; provide validated board artifact cache')
    shutil.copyfile(boot_image,package/'boot-image.bin')
    h=brout/'host/sbin'
    if not (h/'mkfs.ubifs').is_file():h=ROOT/'build/stage2/ram-output/host/sbin'
    if prebuilt is not None and not (h/'mkfs.ubifs').is_file():
        mkfs = shutil.which('mkfs.ubifs')
        ubinize = shutil.which('ubinize')
        if not mkfs or not ubinize or Path(mkfs).parent != Path(ubinize).parent:
            raise ValueError('prebuilt packaging requires mkfs.ubifs and ubinize in one tool directory')
        h = Path(mkfs).parent
    g=profile.nand['ubi_geometry_observed'];nand=profile.nand['geometry']
    preliminary=make_layout(profile,data_size,0)
    run(h/'mkfs.ubifs','-U','-r',tree,'-m',g['min_io_bytes'],'-e',g['leb_bytes'],'-c',preliminary['usable_volume_lebs'],'-x','zlib','-o',package/'rootfs.ubifs')
    layout=make_layout(profile,data_size,(package/'rootfs.ubifs').stat().st_size)
    if layout['data_volume']:
        run(h/'mkfs.ubifs','-U','-r',tree,'-m',g['min_io_bytes'],'-e',g['leb_bytes'],'-c',layout['rootfs_volume_lebs'],'-x','zlib','-o',package/'rootfs.ubifs')
        seed=output/'data-seed'
        for item in ['config/zynqflash','websdr','profiles','bookmarks','apps','hardware','radio','events']:
            (seed/item).mkdir(parents=True,exist_ok=True)
        run(h/'mkfs.ubifs','-U','-r',seed,'-m',g['min_io_bytes'],'-e',g['leb_bytes'],'-c',layout['data_volume']['volume_lebs'],'-x','zlib','-o',package/'data.ubifs')
    (package/'storage-layout.json').write_text(json.dumps(layout,sort_keys=True,indent=2)+'\n')
    cfgubi=output/'ubinize.cfg'
    root_flags=''
    if not layout['data_volume']:root_flags='vol_flags=autoresize\\n'
    ubi_cfg='[rootfs]\\nmode=ubi\\nimage='+str(package/'rootfs.ubifs')+'\\nvol_id=0\\nvol_type=dynamic\\nvol_name=rootfs\\nvol_size='+str(layout['rootfs_volume_bytes'])+'\\n'+root_flags
    if layout['data_volume']:
        ubi_cfg+='\\n[data]\\nmode=ubi\\nimage='+str(package/'data.ubifs')+'\\nvol_id=1\\nvol_type=dynamic\\nvol_name=data\\nvol_size='+str(layout['data_volume']['volume_bytes'])+'\\n'
    cfgubi.write_text(ubi_cfg.replace('\\n','\n'))
    run(h/'ubinize','-o',package/'rootfs.ubi','-p',nand['eraseblock_bytes'],'-m',nand['page_data_bytes'],'-s',nand['page_data_bytes'],'-O',g['vid_header_offset'],'-Q','0x5a463033',cfgubi)
    maintenance=ROOT/'build/stage14'/('v13-linux-current' if profile.board_id.endswith('v1.3') else 'v12-linux-current')/'package'
    if variant=='sdr' and maintenance.is_dir():
        recovery_meta=firmware.verify(maintenance)
        if recovery_meta.get('board_profile')!=profile.board_id:
            raise ValueError('qualified recovery image is for another hardware profile')
        shutil.copyfile(maintenance/'recovery.cpio.gz',package/'recovery.cpio.gz')
    else:
        # A separate sanitized initramfs is the SD/U-Boot recovery route.
        from .initramfs import create as create_initramfs
        ram_init = b"#!/bin/sh\nmount -t devtmpfs devtmpfs /dev\nmount -t proc proc /proc\nmount -t sysfs sysfs /sys\nmkdir -p /run\nmount -t tmpfs tmpfs /run\necho ZYNQFLASH_RAM_READY > /run/zynqflash-state\nexec /sbin/init\n"
        create_initramfs(tree, package/'recovery.cpio.gz', {'init':('file',0o755,ram_init)})
        # create_initramfs normally supplies an init symlink; replace it for recovery.
    # Always construct the RAM FIT with the profile-transformed DTB. Reusing a
    # Stage 15 SDR FIT here would boot the obsolete split NAND partition map.
    recovery_dtb=package/'recovery.dtb'
    shutil.copyfile(package/'system.dtb',recovery_dtb)
    run('fdtput','-t','s',recovery_dtb,'/chosen','bootargs','console=ttyPS0,115200 root=/dev/ram0 rdinit=/init')
    its=package/'recovery.its'
    kernel=(package/'zImage').resolve().as_posix();dtb_path=recovery_dtb.resolve().as_posix();ramdisk=(package/'recovery.cpio.gz').resolve().as_posix()
    its.write_text('/dts-v1/; / { description="ZynqFlash RAM recovery"; #address-cells=<1>; images { k { data=/incbin/("'+kernel+'"); type="kernel"; arch="arm"; os="linux"; compression="none"; load=<0x00200000>; entry=<0x00200000>; hash { algo="sha256"; }; }; f { data=/incbin/("'+dtb_path+'"); type="flat_dt"; arch="arm"; compression="none"; hash { algo="sha256"; }; }; r { data=/incbin/("'+ramdisk+'"); type="ramdisk"; arch="arm"; os="linux"; compression="none"; hash { algo="sha256"; }; }; }; configurations { default="ram"; ram { kernel="k"; fdt="f"; ramdisk="r"; }; }; };\n')
    run('mkimage','-f',its,package/'recovery.itb')
    provenance={'buildroot_config_sha256':sha256_file(package/'buildroot.config'),'reused_existing_build':bool(not config and reuse and not resume),'configured_source':str(cfg.relative_to(ROOT)) if cfg.is_relative_to(ROOT) else str(cfg),'kernel_sha256':sha256_file(z),'rf_validated':False,'data_size_request':data_size}
    if payload is not None:
        provenance['sdr_fpga'] = {'release': 'eRadioSDR v0911', 'manager_sha256': hashlib.sha256(payload).hexdigest()}
    firmware.seal(package,profile,variant,provenance);firmware.verify(package,profile)
    dest=output/(profile.board_id+'-'+variant+'.pkg');firmware.archive(package,dest)
    return dest
