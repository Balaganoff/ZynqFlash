"""Versioned firmware packages with bounded extraction and profile binding."""
from __future__ import annotations
import json
from . import __version__
import tarfile
from pathlib import Path
from .manifest import ManifestError, sha256_file

_STORAGE_PROFILE_FIELDS = ('ubi_bad_peb_reserve','ubi_bad_peb_reserve_evidence','ubi_layout_pebs')

def _legacy_profile_matches(bundled, trusted):
    """Allow Stage 15 packages to omit only Stage 16 UBI planning metadata."""
    import copy
    old=copy.deepcopy(bundled); expected=copy.deepcopy(trusted)
    for value in (old,expected):
        try: installation=value['storage']['nand']['installation']
        except (KeyError,TypeError): return False
        for key in _STORAGE_PROFILE_FIELDS:
            if key in installation and installation[key]!=expected['storage']['nand']['installation'].get(key):
                return False
            installation.pop(key,None)
    return old==expected

def seal(directory, profile, variant, provenance):
    directory=Path(directory)
    (directory/'board-profile.json').write_text(json.dumps(profile.data,sort_keys=True,indent=2)+'\n')
    rows=[{'file':p.name,'size_bytes':p.stat().st_size,'sha256':sha256_file(p)} for p in sorted(directory.iterdir()) if p.is_file() and p.name not in {'manifest.json','SHA256SUMS'}]
    storage_path=directory/'storage-layout.json'
    storage=json.loads(storage_path.read_text()) if storage_path.is_file() else None
    data={'format':'zynqflash-firmware-v3','board_profile':profile.board_id,'variant':variant,'ram_bytes':profile.data['memory']['ddr_bytes'],'nand_geometry':profile.nand['geometry'],'ecc':profile.nand['ecc'],'layout':profile.nand['partitions'],'storage_layout':storage,'boot_compatibility':profile.data['boot'],'boot_chain_policy':'preserve','versions':{'zynqflash':__version__,'linux':'5.15.36-xilinx-v2022.2','buildroot':'2026.08','websdr':'ba5c15b0b90769ebef9562bc251f3f947fab6b32' if variant=='sdr' else None},'provenance':provenance,'artifacts':rows}
    (directory/'manifest.json').write_text(json.dumps(data,sort_keys=True,indent=2)+'\n')
    files=rows+[{'file':'manifest.json','sha256':sha256_file(directory/'manifest.json')}]
    (directory/'SHA256SUMS').write_text(''.join(f"{r['sha256']}  {r['file']}\n" for r in files))
    return data

def verify(directory, profile=None):
    directory=Path(directory)
    data=json.loads((directory/'manifest.json').read_text())
    if data.get('format')!='zynqflash-firmware-v3': raise ManifestError('not a v3 firmware package')
    if data.get('variant') not in {'linux','sdr'}: raise ManifestError('invalid variant')
    if profile and data.get('board_profile')!=profile.board_id: raise ManifestError('firmware hardware profile mismatch')
    seen=set()
    for row in data['artifacts']:
        name=row['file'];p=directory/name
        if Path(name).name!=name or name in {'.','..'} or name in seen or p.is_symlink() or not p.is_file(): raise ManifestError('unsafe or missing artifact '+name)
        seen.add(name)
        if p.stat().st_size!=row['size_bytes'] or sha256_file(p)!=row['sha256']: raise ManifestError('artifact hash/size mismatch '+name)
    required={'board-profile.json','rootfs.ubi','rootfs.ubifs','zImage','system.dtb','boot-image.bin','buildroot.config'}
    if not required<=seen: raise ManifestError('incomplete firmware package')
    if (data.get('storage_layout') or {}).get('data_volume') and 'data.ubifs' not in seen:
        raise ManifestError('firmware declares /data without a UBIFS volume image')
    bundled=json.loads((directory/'board-profile.json').read_text())
    if profile and bundled!=profile.data:
        legacy_storage=data.get('storage_layout') is None
        if not legacy_storage or not _legacy_profile_matches(bundled,profile.data):
            raise ManifestError('bundled profile differs from trusted local profile')
    if (directory/'storage-layout.json').is_file():
        storage=json.loads((directory/'storage-layout.json').read_text())
        if data.get('storage_layout')!=storage or storage.get('board_profile')!=data.get('board_profile'):
            raise ManifestError('storage layout manifest mismatch')
        from .storage import make_layout
        from .profile import BoardProfile
        trusted=profile or BoardProfile.load(directory/'board-profile.json')
        calculated=make_layout(trusted,storage.get('requested_mode','auto'),storage.get('rootfs_image_bytes',0))
        if calculated!=storage:
            raise ManifestError('storage layout does not match NAND geometry and update reserve')
        from .storage import validate_dtb_partitions
        validate_dtb_partitions(trusted,directory/'system.dtb')
    elif data.get('storage_layout') is not None:
        raise ManifestError('manifest describes a missing storage layout')
    from .manifest import _verify_sums_file
    _verify_sums_file(directory,seen|{'manifest.json'})
    return data

def archive(directory, output, *, compression='gz'):
    if compression not in {'gz','xz'}:raise ValueError('unsupported firmware archive compression')
    options={'compresslevel':1} if compression=='gz' else {'preset':9}
    with tarfile.open(output,'w:'+compression,**options) as t:
        for p in sorted(Path(directory).iterdir()):
            if p.is_file():
                info=t.gettarinfo(str(p),arcname=p.name); info.uid=info.gid=info.mtime=0;info.uname=info.gname='';info.mode=0o644
                with p.open('rb') as f:t.addfile(info,f)

def unpack(package, destination):
    destination=Path(destination)
    with tarfile.open(package,'r:*') as t:
        members=t.getmembers()
        if len(members)>100 or sum(m.size for m in members)>1024**3: raise ManifestError('package exceeds extraction budget')
        seen=set()
        for m in members:
            if not m.isfile() or Path(m.name).name!=m.name or m.name in {'.','..'} or m.name in seen: raise ManifestError('unsafe archive entry '+m.name)
            seen.add(m.name)
        destination.mkdir(parents=True,exist_ok=True)
        for m in members:
            with (destination/m.name).open('xb') as out, t.extractfile(m) as inp:
                import shutil
                shutil.copyfileobj(inp,out)
    return destination
