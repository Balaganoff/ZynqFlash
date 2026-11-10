#!/usr/bin/env python3
"""Reassemble every distributed kit and verify SHA256, archive and profile binding."""
from pathlib import Path
import json
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from zynqflash import firmware
from zynqflash.catalog import ready_package
from zynqflash.cli import profile
from zynqflash.manifest import sha256_file

root=Path(__file__).resolve().parents[1]
data=json.loads((root/'zynqflash/data/ready-firmware.json').read_text())
for row in data['firmware']:
    for part in row['parts']:
        path=root/part['file']
        if path.stat().st_size!=part['size_bytes'] or sha256_file(path)!=part['sha256']:
            raise ValueError('distributed firmware part checksum mismatch: '+part['file'])
    package=ready_package(root,row['profile'],row['variant'])
    with tempfile.TemporaryDirectory() as directory:
        firmware.unpack(package,directory)
        result=firmware.verify(directory,profile(row['profile']))
        if result['variant']!=row['variant']:raise ValueError('catalog variant mismatch')
        defaults=Path(directory)/'admin-defaults.json'
        if defaults.exists():
            config=json.loads(defaults.read_text())
            if any(config.get(k) for k in ['admin_password','user_password','api_key','duc_pass','tlimit_exempt_pwd']):
                raise ValueError('reusable kit contains credential values')
    print(row['profile'],row['variant'],row['sha256'],'VERIFIED')
