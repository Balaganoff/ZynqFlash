"""Local connection index; key contents and passwords are never stored here."""
import json
import os
from pathlib import Path
import tempfile


def load(root, target):
    path=Path(root)/'build/target-access.json'
    if not path.exists():return {}
    return json.loads(path.read_text()).get(target.rsplit('@',1)[-1],{})


def remember(root, ssh, state):
    if not ssh.known_hosts or not ssh.identity:return
    path=Path(root)/'build/target-access.json';path.parent.mkdir(parents=True,exist_ok=True)
    entries=json.loads(path.read_text()) if path.exists() else {}
    credentials=(Path(state)/'access.json').resolve()
    previous=entries.get(ssh.host,{})
    entries[ssh.host]={'credentials_file':str(credentials) if credentials.is_file() else previous.get('credentials_file'),
                       'known_hosts':str(Path(ssh.known_hosts).resolve()),
                       'identity':str(Path(ssh.identity).resolve()),'state':str(Path(state).resolve())}
    fd,name=tempfile.mkstemp(dir=path.parent,prefix='target-access-',suffix='.partial')
    try:
        with os.fdopen(fd,'w') as out:json.dump(entries,out,indent=2)
        os.replace(name,path)
    finally:Path(name).unlink(missing_ok=True)
