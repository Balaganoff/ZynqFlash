"""Buildroot-configured root filesystems and profile-specific NAND artifacts."""
from __future__ import annotations
import json
import os
import shutil
import subprocess
from pathlib import Path
from . import firmware, __version__
from .manifest import sha256_file

from .workspace import workspace
ROOT=workspace()
os.environ['PATH']=str(ROOT/'build/host-tools/bin')+os.pathsep+os.environ['PATH']
def run(*args,**kw): subprocess.run(list(map(str,args)),check=True,**kw)
def build(profile, variant, output, *, config=None, reuse=True, authorized_key=None):
    output=Path(output).resolve(); output.mkdir(parents=True,exist_ok=False)
    tree=output/'target'; package=output/'package';package.mkdir()
    if config or not reuse:
        brout=output/'buildroot';brout.mkdir()
        if config: shutil.copyfile(config,brout/'.config')
        cmd=['make','-C',ROOT/'buildroot/upstream',f'O={brout}',f'BR2_EXTERNAL={ROOT/"buildroot/external"}']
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
    (tree/'etc/zynqflash/installation.json').write_text(json.dumps({'profile':profile.board_id,'variant':variant,'version':__version__},sort_keys=True)+'\n')
    (tree/'etc/issue').write_text(f'ZynqFlash Buildroot {variant} / {profile.board_id}\n')
    if variant=='linux':
        shutil.rmtree(tree/'etc/websdr',ignore_errors=True)
        for name in ['S97leds','S98websdr','S51hostkey-id']:(tree/'etc/init.d'/name).unlink(missing_ok=True)
    # Copy previously built, libc-only MTD utilities. Fresh builds use their own outputs.
    for name in ['nanddump','nandwrite','flash_erase','ubiformat','ubiattach','ubidetach','mtdinfo','ubinfo']:
        src=brout/'build/mtd-2.3.1'/name
        if not src.is_file():raise ValueError('enable required MTD maintenance utilities in Buildroot: '+name)
        if not src.is_file():raise ValueError('missing built MTD utility '+name)
        shutil.copy2(src,tree/'usr/sbin'/name)
    shutil.copyfile(cfg,package/'buildroot.config')
    b=profile.data['builder'];z=ROOT/b['kernel_cache'];dtb=ROOT/b['dtb_cache']
    shutil.copyfile(z,package/'zImage');shutil.copyfile(dtb,package/'system.dtb')
    modules=z.parent/'modules/lib/modules'
    if modules.is_dir():shutil.copytree(modules,tree/'lib/modules',dirs_exist_ok=True,symlinks=True)
    install=profile.nand['installation'];idx=install['root_mtd_index']
    # The selected DT must already describe this revision's independently verified map.
    run('fdtput','-t','s',package/'system.dtb','/chosen','bootargs',f'console=ttyPS0,115200 ubi.mtd={idx} root=ubi0:rootfs rootfstype=ubifs rw rootwait')
    if profile.data['boot']['kernel_format']=='uImage':
        run('mkimage','-A','arm','-O','linux','-T','kernel','-C','none','-a','0x00200000','-e','0x00200000','-n',f'ZynqFlash 0.3 {variant}','-d',package/'zImage',package/'uImage')
    else:
        (tree/'boot').mkdir(exist_ok=True);shutil.copyfile(package/'zImage',tree/'boot/zImage');shutil.copyfile(package/'system.dtb',tree/'boot/websdr.dtb')
        boot=profile.data['boot'];k=hex(boot['kernel_load']);d=hex(boot['dtb_load'])
        script=output/'boot.cmd';script.write_text(f'ubi part {install["root_partition"]}\nubifsmount ubi0:rootfs\nubifsload {k} /boot/zImage\nubifsload {d} /boot/websdr.dtb\nsetenv bootargs console=ttyPS0,115200 ubi.mtd={idx} root=ubi0:rootfs rootfstype=ubifs rw rootwait\nbootz {k} - {d}\n')
        slot=install['slots']['boot-script']
        if slot.get('preserve_existing'):shutil.copyfile(ROOT/slot['artifact_source'],package/'boot.scr')
        else:run('mkimage','-A','arm','-T','script','-C','none','-n','ZynqFlash NAND boot','-d',script,package/'boot.scr')
    boot_image=ROOT/b['boot_image_cache']
    if not boot_image.is_file():raise ValueError('missing reference BootGen image; provide validated board artifact cache')
    shutil.copyfile(boot_image,package/'boot-image.bin')
    h=brout/'host/sbin'
    if not (h/'mkfs.ubifs').is_file():h=ROOT/'build/stage2/ram-output/host/sbin'
    g=profile.nand['ubi_geometry_observed'];nand=profile.nand['geometry']
    run(h/'mkfs.ubifs','-U','-r',tree,'-m',g['min_io_bytes'],'-e',g['leb_bytes'],'-c',install['max_lebs'],'-x','zlib','-o',package/'rootfs.ubifs')
    cfgubi=output/'ubinize.cfg';cfgubi.write_text(f'[rootfs]\nmode=ubi\nimage={package/"rootfs.ubifs"}\nvol_id=0\nvol_type=dynamic\nvol_name=rootfs\nvol_size={install["ubi_initial_mib"]}MiB\nvol_flags=autoresize\n')
    run(h/'ubinize','-o',package/'rootfs.ubi','-p',nand['eraseblock_bytes'],'-m',nand['page_data_bytes'],'-s',nand['page_data_bytes'],'-O',g['vid_header_offset'],'-Q','0x5a463033',cfgubi)
    maintenance=ROOT/'build/stage14'/('v13-linux-current' if profile.board_id.endswith('v1.3') else 'v12-linux-current')/'package'
    if variant=='sdr' and maintenance.is_dir():
        firmware.verify(maintenance,profile)
        for name in ['recovery.itb','recovery.cpio.gz']:
            shutil.copyfile(maintenance/name,package/name)
    else:
        # A separate sanitized initramfs is the SD/U-Boot recovery route.
        from .initramfs import create as create_initramfs
        ram_init = b"#!/bin/sh\nmount -t devtmpfs devtmpfs /dev\nmount -t proc proc /proc\nmount -t sysfs sysfs /sys\nmkdir -p /run\nmount -t tmpfs tmpfs /run\necho ZYNQFLASH_RAM_READY > /run/zynqflash-state\nexec /sbin/init\n"
        create_initramfs(tree, package/'recovery.cpio.gz', {'init':('file',0o755,ram_init)})
        # create_initramfs normally supplies an init symlink; replace it for recovery.
        shutil.copyfile(package/'system.dtb',output/'recovery.dtb')
        run('fdtput','-t','s',output/'recovery.dtb','/chosen','bootargs','console=ttyPS0,115200 root=/dev/ram0 rdinit=/init')
        its=output/'recovery.its'
        its.write_text('/dts-v1/; / { description="ZynqFlash RAM recovery"; #address-cells=<1>; images { k { data=/incbin/("package/zImage"); type="kernel"; arch="arm"; os="linux"; compression="none"; load=<0x00200000>; entry=<0x00200000>; hash { algo="sha256"; }; }; f { data=/incbin/("recovery.dtb"); type="flat_dt"; arch="arm"; compression="none"; hash { algo="sha256"; }; }; r { data=/incbin/("package/recovery.cpio.gz"); type="ramdisk"; arch="arm"; os="linux"; compression="none"; hash { algo="sha256"; }; }; }; configurations { default="ram"; ram { kernel="k"; fdt="f"; ramdisk="r"; }; }; };\n')
        run('mkimage','-f',its,package/'recovery.itb')
    provenance={'buildroot_config_sha256':sha256_file(package/'buildroot.config'),'reused_existing_build':bool(not config and reuse),'configured_source':str(cfg.relative_to(ROOT)) if cfg.is_relative_to(ROOT) else str(cfg),'kernel_sha256':sha256_file(z),'rf_validated':False}
    firmware.seal(package,profile,variant,provenance);firmware.verify(package,profile)
    dest=output/(profile.board_id+'-'+variant+'.pkg');firmware.archive(package,dest)
    return dest
