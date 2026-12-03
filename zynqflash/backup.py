"""Live NAND acquisition, format semantics, geometry and checksummed recovery files."""
from __future__ import annotations
import json
import re
import shlex
from datetime import datetime, timezone
from pathlib import Path
from .hardware.detect import inspect,qualify
from .manifest import sha256_file,ManifestError

def acquire(ssh,profile,output,*,raw=False,audit_tool=None,sd=None,log=None,known_test_page=False):
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    info=inspect(ssh);qualify(profile,info)
    maps={}
    if audit_tool:
        ssh.upload(audit_tool,'/run/zynqflash-badblocks');ssh.run('chmod 700 /run/zynqflash-badblocks',mutate=True)
    files=[]
    total=sum(p['size']//p['writesize']*(p['writesize']+p['oobsize']) for p in info['mtd'])
    completed=0
    for part in sorted(info['mtd'],key=lambda m:m['offset']):
        dev=part['device'];name=dev+'-'+part['name']+'.'+('noecc-oob' if raw else 'ecc-oob')+'.bin'
        if audit_tool:
            report=ssh.run('/run/zynqflash-badblocks /dev/'+dev,timeout=120)
            bad=[int(s) for s in re.findall(r'bad block=(\d+)',report)]
            maps[dev]={'bad_blocks':bad,'method':'MEMGETBADBLOCK physical marker scan','output':report}
        else: maps[dev]={'bad_blocks':None,'method':'not collected; supply --audit-tool for physical map'}
        expected=(part['size']//part['writesize'])*(part['writesize']+part['oobsize'])
        command='nanddump -q --bb=dumpbad -o '+('-n ' if raw else '')+'/dev/'+dev
        if log is not None and hasattr(ssh, 'download_measured'):
            from .engines.nand import journal
            journal(log,'backup_reading',processed_bytes=completed,total_bytes=total)
            ssh.download_measured(command, output/name,
                lambda count: journal(log,'backup_reading',processed_bytes=completed+count,total_bytes=total))
        else:
            ssh.download(command,output/name)
        if (output/name).stat().st_size!=expected:raise ManifestError('NAND dump incomplete: '+name)
        files.append({'file':name,'size_bytes':expected,'sha256':sha256_file(output/name),'mtd':part})
        completed+=expected
    if sd:
        if not re.fullmatch(r'/dev/mmcblk\d+',sd):raise ManifestError('SD must be an explicitly inspected whole mmc block device')
        ssh.download('dd if='+shlex.quote(sd)+' bs=1M',output/'sd.img',timeout=7200)
        files.append({'file':'sd.img','size_bytes':(output/'sd.img').stat().st_size,'sha256':sha256_file(output/'sd.img'),'kind':'sd-raw'})
    post=inspect(ssh)
    test_page_device=None
    if known_test_page and not raw:
        boot=next(row for row in files if row.get('mtd',{}).get('name')=='boot-area')
        mtd=boot['mtd']; device=mtd['device']; offset=0x800000
        measured=next(row for row in post['mtd'] if row['device']==device)
        pattern=bytes(range(256))*8+bytes([255])*64
        if (mtd['writesize'],mtd['oobsize'],measured['ecc_failures'])==(2048,64,1):
            with (output/boot['file']).open('rb') as stream:
                stream.seek(offset//2048*2112)
                captured=stream.read(2112)
            if captured==pattern:
                diagnostic=ssh.run(f'nanddump -q --bb=padbad -s {offset} -l 2048 -f /dev/null /dev/{device} 2>&1')
                if diagnostic.strip()=='ECC: 1 uncorrectable bitflip(s) at offset 0x00800000':
                    test_page_device=device
    qualify(profile,post,verified_test_page_device=test_page_device)
    coverage=sum(p['size'] for p in info['mtd'])
    data={'format':'zynqflash-backup-v3','created_utc':datetime.now(timezone.utc).isoformat(),'board_profile':profile.board_id,'acquisition':'Linux MTD '+('noecc requested; chip-level ECC bypass is not independently certified' if raw else 'ECC-aware main+OOB; not a raw write-back format'),'consistent_root_snapshot':info.get('root_type') in {'tmpfs','rootfs'},'coverage_bytes':coverage,'whole_nand_covered':coverage==profile.nand['geometry']['size_bytes'],'inventory':info,'post_read_inventory':post,'bad_block_maps':maps,'files':files,'components':{'bootloader_environment_kernel':'contained in boot-area physical ranges','rootfs':'contained in rootfs partition','oob':'interleaved after each data page; never blindly replay'}}
    if test_page_device:
        data['verified_protected_test_page']={'device':test_page_device,'offset_bytes':0x800000}
    (output/'backup-manifest.json').write_text(json.dumps(data,indent=2)+'\n')
    (output/'SHA256SUMS').write_text(''.join(f"{r['sha256']}  {r['file']}\n" for r in files)+f'{sha256_file(output/"backup-manifest.json")}  backup-manifest.json\n')
    verify(output,log=log)
    return data

def verify(directory, *, log=None):
    directory=Path(directory);data=json.loads((directory/'backup-manifest.json').read_text())
    if data.get('format')!='zynqflash-backup-v3':raise ManifestError('unsupported live backup')
    seen=set()
    measured={}
    total=sum(r['size_bytes'] for r in data['files'])
    completed=0
    if log is not None:
        from .engines.nand import journal
        journal(log,'backup_checking',processed_bytes=0,total_bytes=total)
    for r in data['files']:
        name=r['file'];p=directory/name
        if name in seen or Path(name).name!=name or name in {'.','..'} or p.is_symlink() or not p.is_file():raise ManifestError('unsafe backup entry')
        seen.add(name)
        def report(count):
            if count % (8*1024**2)==0 or count==r['size_bytes']:
                journal(log,'backup_checking',processed_bytes=completed+count,total_bytes=total)
        if p.stat().st_size!=r['size_bytes'] or sha256_file(p,progress=report if log is not None else None)!=r['sha256']:raise ManifestError('backup integrity failure '+name)
        measured[name]=r['sha256']
        completed+=r['size_bytes']
    from .manifest import _verify_sums_file
    _verify_sums_file(directory,seen|{'backup-manifest.json'},measured=measured)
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
