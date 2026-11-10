"""Assemble checksum-pinned ready firmware distributed with the checkout/kit."""
import hashlib
import json
from pathlib import Path
import os
import tempfile


def ready_package(root, profile, variant, *, catalog=None):
    root=Path(root).resolve()
    catalog=Path(catalog) if catalog else Path(__file__).parent/'data/ready-firmware.json'
    data=json.loads(catalog.read_text())
    matches=[r for r in data['firmware'] if r['profile']==profile and r['variant']==variant]
    if len(matches)!=1:
        raise ValueError('no ready firmware for this hardware/variant; see qualification table')
    entry=matches[0]
    cache=root/'build/firmware-cache';cache.mkdir(parents=True,exist_ok=True)
    output=cache/(entry['sha256']+'.pkg')
    if output.exists():
        with output.open('rb') as stream:
            digest=hashlib.file_digest(stream,'sha256').hexdigest() if hasattr(hashlib,'file_digest') else _digest(stream)
        if digest==entry['sha256']:return output
        raise ValueError('cached ready firmware checksum mismatch')
    fd,name=tempfile.mkstemp(prefix=entry['sha256']+'.',suffix='.partial',dir=cache)
    temporary=Path(name)
    digest=hashlib.sha256();size=0
    try:
        with os.fdopen(fd,'wb') as out:
            for row in entry['parts']:
                relative=Path(row['file'])
                if relative.is_absolute() or '..' in relative.parts:
                    raise ValueError('invalid ready firmware part path')
                part=root/relative
                if part.is_symlink() or not part.is_file() or not part.resolve().is_relative_to(root):
                    raise ValueError('ready firmware part missing; obtain the complete published kit: '+str(relative))
                if not 0<row['size_bytes']<=4*1024*1024 or part.stat().st_size!=row['size_bytes']:
                    raise ValueError('ready firmware part size mismatch')
                payload=part.read_bytes()
                if len(payload)!=row['size_bytes'] or hashlib.sha256(payload).hexdigest()!=row['sha256']:
                    raise ValueError('ready firmware part checksum mismatch: '+str(relative))
                digest.update(payload);size+=len(payload);out.write(payload)
        if size!=entry['size_bytes'] or digest.hexdigest()!=entry['sha256']:
            raise ValueError('assembled ready firmware checksum mismatch')
        os.replace(temporary,output)
    finally:
        temporary.unlink(missing_ok=True)
    return output


def _digest(stream):
    digest=hashlib.sha256()
    while block:=stream.read(1024*1024):digest.update(block)
    return digest.hexdigest()
