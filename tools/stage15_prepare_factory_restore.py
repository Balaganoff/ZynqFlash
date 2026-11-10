#!/usr/bin/env python3
"""Derive a local 0.3-engine recovery snapshot from the pinned V1.3 original.

No device writes. ECC-aware input is never replayed as raw OOB. Not a general
factory firmware downloader or bootloader recovery utility.
"""
import argparse
import copy
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from zynqflash import backup
from zynqflash.manifest import sha256_file

ORIGINAL_SHA256='a98af619a0d4d623fa42a10c47a43877d83e97b62477477775ac307fd2b64d25'

def prepare(original,template,output):
    original=Path(original);output=Path(output)
    if sha256_file(original)!=ORIGINAL_SHA256:
        raise ValueError('original snapshot SHA256 does not match qualified source')
    current=backup.verify(template)
    if current['board_profile']!='antminer-s9-xc7010-v1.3' or not current['whole_nand_covered']:
        raise ValueError('requires a complete V1.3 target-layout snapshot')
    if not current['consistent_root_snapshot']:
        raise ValueError('template must have been captured from detached RAM root')
    if any(m['bad_blocks']!=[] for m in current['bad_block_maps'].values()):
        raise ValueError('factory replay with bad-block relocation is not qualified')
    page,oob,erase,total=2048,64,131072,256*1024*1024
    if original.stat().st_size!=total//page*(page+oob):
        raise ValueError('original capture has incorrect size')
    with original.open('rb') as inp:
        for block in range(total//erase):
            for first in range(2):
                inp.seek((block*(erase//page)+first)*(page+oob)+page)
                if inp.read(2)!=b'\xff\xff':
                    raise ValueError('original bad-block marker found; cannot use fixed offsets')
    output.mkdir(parents=True,exist_ok=False)
    result=copy.deepcopy(current)
    result['acquisition']='OFFLINE derived original ECC-aware main+OOB, mapped to qualified target layout; NOT raw write-back'
    result['factory_source']={'sha256':ORIGINAL_SHA256,'original_runtime_layout':False,
        'note':'inventory records the qualified recovery layout, not original factory partition labels'}
    with original.open('rb') as inp:
        for row in result['files']:
            m=row.get('mtd')
            if not m:raise ValueError('unexpected non-NAND input in template')
            if (m['writesize'],m['oobsize'],m['erasesize'])!=(page,oob,erase):
                raise ValueError('template NAND geometry differs from original')
            inp.seek(m['offset']//page*(page+oob))
            data=inp.read(m['size']//page*(page+oob))
            if len(data)!=row['size_bytes']:raise ValueError('partition slice truncated')
            dest=output/row['file'];dest.write_bytes(data);row['sha256']=sha256_file(dest)
    manifest=output/'backup-manifest.json'
    manifest.write_text(json.dumps(result,indent=2)+'\n')
    (output/'SHA256SUMS').write_text(''.join(f"{r['sha256']}  {r['file']}\n" for r in result['files'])+f'{sha256_file(manifest)}  backup-manifest.json\n')
    backup.verify(output)
    return output

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--original',required=True,type=Path)
    p.add_argument('--template',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    a=p.parse_args()
    print(prepare(a.original,a.template,a.output))
