"""Automatic host-side custom rootfs builds, reusing ready kernel/DTB/boot inputs."""
from pathlib import Path
import json
import hashlib
import shutil
import subprocess
import tarfile
import urllib.request
from . import firmware,builder
from .configuration import COMPONENTS,select
from .manifest import sha256_file

BUILDROOT_COMMIT='d5180309b1b66ef3b8eaccca70ad69be8e0729a1'
SDK='armv7-eabihf--glibc--stable-2026.08-1'
SDK_SHA256='9b7e25a74e87dac1e05d399444295e254a3073a056101e3197a859490e5701cd'


def host_inputs(root):
    root=Path(root)
    required=['make','gcc','g++','git','rsync','cpio','file','patch','perl','tar','gzip','bzip2','xz','wget','fdtput','mkimage']
    missing=[name for name in required if not shutil.which(name)]
    if missing:raise ValueError('custom build needs host tools: '+', '.join(missing)+'; see docs/INSTALL_HOST.md')
    source=root/'buildroot/upstream'
    if not source.exists():
        source.parent.mkdir(parents=True,exist_ok=True)
        subprocess.run(['git','clone','--no-checkout','--filter=blob:none','https://gitlab.com/buildroot.org/buildroot.git',str(source)],check=True)
        subprocess.run(['git','-C',str(source),'checkout','--detach',BUILDROOT_COMMIT],check=True)
    sha=subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()
    if sha!=BUILDROOT_COMMIT:raise ValueError('existing Buildroot checkout differs from pinned commit')
    toolchains=root/'build/toolchains';directory=toolchains/SDK
    if not (directory/'bin/arm-buildroot-linux-gnueabihf-gcc').is_file():
        downloads=root/'build/downloads';downloads.mkdir(parents=True,exist_ok=True)
        archive=downloads/(SDK+'.tar.xz')
        if not archive.exists():
            temporary=archive.with_suffix('.partial')
            url='https://toolchains.bootlin.com/downloads/releases/toolchains/armv7-eabihf/tarballs/'+archive.name
            print('Downloading pinned Bootlin toolchain',flush=True)
            with urllib.request.urlopen(url,timeout=60) as inp,temporary.open('xb') as out:
                shutil.copyfileobj(inp,out)
            if sha256_file(temporary)!=SDK_SHA256:raise ValueError('toolchain download checksum mismatch')
            temporary.rename(archive)
        if sha256_file(archive)!=SDK_SHA256:raise ValueError('toolchain archive checksum mismatch')
        toolchains.mkdir(parents=True,exist_ok=True)
        with tarfile.open(archive,'r:xz') as tar:
            for member in tar:
                path=Path(member.name)
                if path.is_absolute() or '..' in path.parts or not path.parts or path.parts[0]!=SDK:
                    raise ValueError('toolchain archive path outside pinned SDK')
            if hasattr(tarfile,'data_filter'):
                tar.extractall(toolchains,filter='data')
            else:
                raise ValueError('custom build requires Python security updates supporting tarfile.data_filter')


def build_custom(root,profile,variant,base_package,*,components=None,config=None,data_size='auto'):
    import tempfile
    root=Path(root)
    selected=set(x.strip() for x in (components or '').split(',') if x.strip())
    if selected-COMPONENTS.keys():raise ValueError('unknown components: '+', '.join(sorted(selected-COMPONENTS.keys())))
    with tempfile.TemporaryDirectory() as directory:
        firmware.unpack(base_package,directory)
        migration_source=False
        try:metadata=firmware.verify(directory,profile)
        except Exception as exc:
            # A Stage 15 package is valid input for the one-time V1.3 map
            # migration only when its embedded profile exactly matches an
            # explicitly declared legacy map in the trusted current profile.
            import copy
            legacy_matches=[]
            for legacy_name,legacy_parts in profile.nand.get('legacy_partitions',{}).items():
                old=copy.deepcopy(profile.data);nand=old['storage']['nand']
                nand['partitions']=copy.deepcopy(legacy_parts);nand.pop('legacy_partitions',None)
                old_root_bytes=legacy_parts[profile.nand['installation']['root_partition']]['size_bytes']
                nand['installation']['max_lebs']=old_root_bytes//nand['geometry']['eraseblock_bytes']
                from .profile import BoardProfile
                try:legacy_matches.append((legacy_name,firmware.verify(directory,BoardProfile(profile.path,old))))
                except Exception:pass
            if len(legacy_matches)!=1:raise exc
            metadata=legacy_matches[0][1]
            migration_source=True
        current_storage=metadata.get('storage_layout') or {}
        if (not migration_source and not config and not components and current_storage.get('requested_mode')==data_size):
            return Path(base_package)
        if not config and not components:
            # A storage-only package change reuses the already built Buildroot
            # target, kernel, DTB and boot artifacts; only rootfs/UBI are repacked.
            layout_id=json.dumps(profile.nand['partitions'],sort_keys=True)
            identity=hashlib.sha256((sha256_file(Path(base_package))+profile.board_id+variant+str(data_size)+layout_id).encode()).hexdigest()
            output=root/'build/repacked-firmware'/identity
            result=output/(profile.board_id+'-'+variant+'.pkg')
            if result.exists():
                firmware.verify(output/'package',profile)
                return result
            return builder.build(profile,variant,output,reuse=True,data_size=data_size)
        actual=set((Path(directory)/'buildroot.config').read_text().splitlines())
        if not config and all(symbol+'=y' in actual for name in selected for symbol in COMPONENTS[name]):
            return Path(base_package)
        # The new rootfs build consumes the already-qualified kernel/DTB/BootGen.
        for key,name in [('kernel_cache','zImage'),('dtb_cache','system.dtb'),('boot_image_cache','boot-image.bin')]:
            destination=root/profile.data['builder'][key]
            if not destination.exists():
                destination.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(Path(directory)/name,destination)
        base=Path(config) if config else root/'buildroot/external/configs'/profile.data['builder']['defconfig'].format(variant=variant)
        patch_digest=hashlib.sha256()
        external = root/'buildroot/external'
        patches = list((external/'patches').rglob('*.patch'))
        patches.extend((external/'package/websdr').glob('*.patch'))
        for patch in sorted(patches):
            patch_digest.update(str(patch.relative_to(root)).encode());patch_digest.update(patch.read_bytes())
        identity=hashlib.sha256(patch_digest.digest()+base.read_bytes()+'\n'.join(sorted(selected)).encode()+str(data_size).encode()+json.dumps(profile.nand['partitions'],sort_keys=True).encode()+sha256_file(Path(base_package)).encode()).hexdigest()
        output=root/'build/custom-firmware'/identity
        result=output/(profile.board_id+'-'+variant+'.pkg')
        if result.exists():
            existing=firmware.verify(output/'package',profile)
            reference=sha256_file(Path(directory)/'recovery.itb')
            if existing.get('provenance',{}).get('maintenance_reference_sha256')!=reference:
                for name in ['recovery.itb','recovery.cpio.gz']:
                    shutil.copyfile(Path(directory)/name,output/'package'/name)
                existing['provenance']['maintenance_reference_sha256']=reference
                firmware.seal(output/'package',profile,variant,existing['provenance'])
                firmware.archive(output/'package',result)
            return result
        host_inputs(root)
        saved=root/'configs'/('automatic-'+identity+'.config')
        select(base,saved,components or '')
        print('Building custom Buildroot rootfs; qualified kernel and bootloader are reused',flush=True)
        result=builder.build(profile,variant,output,config=saved,reuse=False,data_size=data_size)
        # Preserve the user's input identity separately from the resolved Buildroot config.
        provenance=firmware.verify(output/'package',profile)['provenance']
        provenance['requested_config_sha256']=sha256_file(Path(config)) if config else None
        provenance['requested_components']=sorted(selected)
        provenance['buildroot_commit']=BUILDROOT_COMMIT
        provenance['toolchain_archive_sha256']=SDK_SHA256
        provenance['external_patches_sha256']=patch_digest.hexdigest()
        for name in ['recovery.itb','recovery.cpio.gz']:
            shutil.copyfile(Path(directory)/name,output/'package'/name)
        provenance['maintenance_reference_sha256']=sha256_file(Path(directory)/'recovery.itb')
        firmware.seal(output/'package',profile,variant,provenance)
        firmware.archive(output/'package',result)
        return result
