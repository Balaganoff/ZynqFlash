"""Live NAND acquisition, format semantics, geometry and checksummed recovery files."""
from __future__ import annotations
import json
import re
import shlex
from datetime import datetime, timezone
from pathlib import Path
from .hardware.detect import inspect,qualify
from .manifest import sha256_file,ManifestError

def acquire(ssh,profile,output,*,raw=False,audit_tool=None,sd=None):
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    info=inspect(ssh);qualify(profile,info)
    maps={}
    if audit_tool:
        ssh.upload(audit_tool,'/run/zynqflash-badblocks');ssh.run('chmod 700 /run/zynqflash-badblocks',mutate=True)
    files=[]
    for part in sorted(info['mtd'],key=lambda m:m['offset']):
        dev=part['device'];name=dev+'-'+part['name']+'.'+('noecc-oob' if raw else 'ecc-oob')+'.bin'
        if audit_tool:
            report=ssh.run('/run/zynqflash-badblocks /dev/'+dev,timeout=120)
            bad=[int(s) for s in re.findall(r'bad block=(\d+)',report)]
            maps[dev]={'bad_blocks':bad,'method':'MEMGETBADBLOCK physical marker scan','output':report}
        else: maps[dev]={'bad_blocks':None,'method':'not collected; supply --audit-tool for physical map'}
        ssh.download('nanddump -q --bb=dumpbad -o '+('-n ' if raw else '')+'/dev/'+dev,output/name)
        expected=(part['size']//part['writesize'])*(part['writesize']+part['oobsize'])
        if (output/name).stat().st_size!=expected:raise ManifestError('NAND dump incomplete: '+name)
        files.append({'file':name,'size_bytes':expected,'sha256':sha256_file(output/name),'mtd':part})
    if sd:
        if not re.fullmatch(r'/dev/mmcblk\d+',sd):raise ManifestError('SD must be an explicitly inspected whole mmc block device')
        ssh.download('dd if='+shlex.quote(sd)+' bs=1M',output/'sd.img',timeout=7200)
        files.append({'file':'sd.img','size_bytes':(output/'sd.img').stat().st_size,'sha256':sha256_file(output/'sd.img'),'kind':'sd-raw'})
    post=inspect(ssh);qualify(profile,post)
    coverage=sum(p['size'] for p in info['mtd'])
    data={'format':'zynqflash-backup-v3','created_utc':datetime.now(timezone.utc).isoformat(),'board_profile':profile.board_id,'acquisition':'Linux MTD '+('noecc requested; chip-level ECC bypass is not independently certified' if raw else 'ECC-aware main+OOB; not a raw write-back format'),'consistent_root_snapshot':info.get('root_type') in {'tmpfs','rootfs'},'coverage_bytes':coverage,'whole_nand_covered':coverage==profile.nand['geometry']['size_bytes'],'inventory':info,'post_read_inventory':post,'bad_block_maps':maps,'files':files,'components':{'bootloader_environment_kernel':'contained in boot-area physical ranges','rootfs':'contained in rootfs partition','oob':'interleaved after each data page; never blindly replay'}}
    (output/'backup-manifest.json').write_text(json.dumps(data,indent=2)+'\n')
    (output/'SHA256SUMS').write_text(''.join(f"{r['sha256']}  {r['file']}\n" for r in files)+f'{sha256_file(output/"backup-manifest.json")}  backup-manifest.json\n')
    verify(output)
    return data

def verify(directory):
    directory=Path(directory);data=json.loads((directory/'backup-manifest.json').read_text())
    if data.get('format')!='zynqflash-backup-v3':raise ManifestError('unsupported live backup')
    seen=set()
    for r in data['files']:
        name=r['file'];p=directory/name
        if name in seen or Path(name).name!=name or name in {'.','..'} or p.is_symlink() or not p.is_file():raise ManifestError('unsafe backup entry')
        seen.add(name)
        if p.stat().st_size!=r['size_bytes'] or sha256_file(p)!=r['sha256']:raise ManifestError('backup integrity failure '+name)
    from .manifest import _verify_sums_file
    _verify_sums_file(directory,seen|{'backup-manifest.json'})
    return data

def main_area(directory,row,output,*,offset=0,length=None):
    """Decode logical main bytes; no generated ECC/OOB and no raw write-back claim."""
    m=row['mtd'];page=m['writesize'];oob=m['oobsize'];remaining=length if length is not None else m['size']-offset
    if offset%page or remaining<0 or offset+remaining>m['size']:raise ManifestError('backup slice outside MTD')
    with (Path(directory)/row['file']).open('rb') as inp,Path(output).open('wb') as out:
        inp.seek((offset//page)*(page+oob))
        while remaining:
            b=inp.read(page+oob)
            if len(b)!=page+oob:raise ManifestError('truncated backup page')
            n=min(page,remaining);out.write(b[:n]);remaining-=n
