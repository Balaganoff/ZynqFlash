"""Prepare reusable firmware from qualified artifacts without owner credentials."""
import json
from pathlib import Path
import shutil
import tarfile
from .manifest import sha256_file

WEBSDR_ARCHIVE='websdr-ba5c15b0b90769ebef9562bc251f3f947fab6b32-git4.tar.gz'
WEBSDR_SHA256='84920f9aec69a09931021bd8f4d76bd2c8cfdd19f4d62c3e4280026f7e1f3e71'


def clean(tree, *, sdr_source=None, board_id=None):
    tree=Path(tree)
    for name in ['root/.ssh','etc/dropbear','var/lib/dropbear','var/lib/seedrng',
                 'etc/zynqflash/user','root/.ash_history','root/.bash_history']:
        p=tree/name
        if p.is_symlink() or p.is_file():p.unlink()
        elif p.is_dir():shutil.rmtree(p)
    for name in ['root/.ssh','etc/dropbear']:
        (tree/name).mkdir(parents=True,exist_ok=True)
        (tree/name).chmod(0o700)
    network=tree/'etc/network/interfaces'
    network.parent.mkdir(parents=True,exist_ok=True)
    network.write_text('auto lo\niface lo inet loopback\nauto eth0\niface eth0 inet dhcp\n')
    (tree/'etc/init.d/S51hostkey-id').unlink(missing_ok=True)
    if sdr_source:
        archive=Path(sdr_source)
        if sha256_file(archive)!=WEBSDR_SHA256:
            raise ValueError('pristine eRadioSDR archive checksum mismatch')
        config=tree/'etc/websdr'
        profiles={p.name:p.read_bytes() for p in (config/'profiles.d').glob('*.json')}
        shutil.rmtree(config,ignore_errors=True);config.mkdir(parents=True)
        prefix=WEBSDR_ARCHIVE.removesuffix('-git4.tar.gz')+'/config/'
        with tarfile.open(archive,'r:gz') as source:
            for member in source:
                if not member.name.startswith(prefix) or not member.isfile():continue
                relative=Path(member.name[len(prefix):])
                if len(relative.parts)!=1:continue
                with source.extractfile(member) as inp:
                    (config/relative).write_bytes(inp.read())
        admin=json.loads((config/'admin.json').read_text())
        for key in ['user_password','admin_password','api_key','duc_pass','tlimit_exempt_pwd','rev_user','rev_host']:
            admin[key]=''
        for key in ['admin_auto_login','user_auto_login','sdr_hu_register','kiwisdr_com_register','duc_enable','update_install']:
            admin[key]=False
        admin['port']=8073;admin['enable_gps']=False
        (config/'admin.json').write_text(json.dumps(admin,indent=2)+'\n')
        (config/'profiles.d').mkdir()
        for name,data in profiles.items():
            if board_id:
                document=json.loads(data);document['board']=board_id
                data=(json.dumps(document,indent=2)+'\n').encode()
            (config/'profiles.d'/name).write_bytes(data)
        (config/'active-profile').write_text('sdr\n')
        return admin
