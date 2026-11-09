"""Deterministic newc initramfs, including device nodes without host root."""
from __future__ import annotations
import gzip
import os
import stat
from pathlib import Path

def create(tree,output,overrides=None):
    tree=Path(tree);overrides=overrides or {};entries={str(p.relative_to(tree)):p for p in tree.rglob('*')}
    entries.update(overrides)
    entries.setdefault('init',('symlink','/sbin/init'))
    entries['dev/console']=('node',5,1);entries['dev/null']=('node',1,3)
    with Path(output).open('wb') as raw,gzip.GzipFile(fileobj=raw,mode='wb',mtime=0,filename='') as out:
        def write(name,mode,data=b'',major=0,minor=0,ino=1):
            name=name.encode()+b'\0';values=[ino,mode,0,0,1,0,len(data),0,0,major,minor,len(name),0]
            header=b'070701'+b''.join(f'{v:08x}'.encode() for v in values)
            out.write(header+name);out.write(b'\0'*((-len(header)-len(name))%4));out.write(data);out.write(b'\0'*((-len(data))%4))
        for ino,(name,value) in enumerate(sorted(entries.items()),1):
            if isinstance(value,tuple):
                if value[0]=='symlink':write(name,stat.S_IFLNK|0o777,value[1].encode(),ino=ino)
                elif value[0]=='node':write(name,stat.S_IFCHR|0o600,major=value[1],minor=value[2],ino=ino)
                else:write(name,stat.S_IFREG|value[1],value[2],ino=ino)
            else:
                st=value.lstat()
                if stat.S_ISLNK(st.st_mode):data=os.readlink(value).encode()
                elif stat.S_ISREG(st.st_mode):data=value.read_bytes()
                elif stat.S_ISDIR(st.st_mode):data=b''
                else:continue
                write(name,st.st_mode,data,ino=ino)
        write('TRAILER!!!',0)
