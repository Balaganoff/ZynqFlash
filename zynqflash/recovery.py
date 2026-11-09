"""Recovery paths: checked SSH restoration, UART RAM boot and SD staging."""
from __future__ import annotations
import json
import re
import shutil
import time
from pathlib import Path
from . import backup
from .engines.nand import enter_ram,restore

def recover(a,profile,ssh):
    if a.method=='ssh':
        if not a.backup:raise ValueError('--backup DIRECTORY is required')
        data=backup.verify(a.backup)
        if data['board_profile']!=profile.board_id:raise ValueError('backup/profile mismatch')
        print('Restore ECC-aware rootfs and profile kernel/DTB/script slots; preserve boot chain and BBT')
        if a.apply:
            from .cli import audit_tool
            ssh.guard_write();enter_ram(ssh);restore(ssh,profile,a.backup,log=a.log,audit_tool=audit_tool())
            if a.reboot:ssh.run('sync; reboot',mutate=True,check=False)
        return 0
    if a.method=='sd':
        if not a.ram_fit or not a.boot_image or not a.output:raise ValueError('SD staging needs --ram-fit FILE --boot-image FILE --output DIRECTORY')
        out=Path(a.output);out.mkdir(parents=True,exist_ok=False)
        shutil.copyfile(a.ram_fit,out/'recovery.itb');shutil.copyfile(a.boot_image,out/'BOOT.BIN')
        addr=hex(profile.data['boot'].get('ram_fit_load',0x08000000))
        (out/'uEnv.txt').write_text(f'uenvcmd=fatload mmc 0 {addr} recovery.itb && iminfo {addr} && bootm {addr}\n')
        (out/'README.txt').write_text('Copy to an inspected FAT SD boot partition. Use a board-qualified SD BOOT.BIN and SD straps. NAND is not modified by preparing or booting this RAM FIT. FSBL/JTAG replacement recovery is not certified.\n')
        print(out);return 0
    if not a.port or not a.ram_fit:raise ValueError('UART RAM boot needs --port and --ram-fit (SD/TFTP filename)')
    if not re.fullmatch(r'[A-Za-z0-9_./-]+',a.ram_fit):raise ValueError('unsafe RAM FIT filename')
    addr=profile.data['boot'].get('ram_fit_load',0x08000000)
    commands=[]
    if a.serverip:
        import ipaddress
        ipaddress.IPv4Address(a.serverip)
        commands += ['setenv serverip '+a.serverip, f'tftpboot {addr:#x} {a.ram_fit}']
    else:commands += [f'fatload mmc 0 {addr:#x} {a.ram_fit}']
    commands += [f'iminfo {addr:#x}',f'bootm {addr:#x}']
    print(json.dumps({'uart':a.port,'commands':commands,'nand_write':False,'requires':'already stopped U-Boot; reachable SD file or external TFTP server'},indent=2))
    if not a.apply:return 0
    import serial
    port=Path(a.port).resolve(strict=True)
    import fcntl
    lock=open('/tmp/websdr-uart-'+port.name+'.lock','a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    s=serial.Serial(port=None,baudrate=115200,timeout=.1,exclusive=True);s.dtr=False;s.rts=False;s.port=str(port)
    def read_prompt(timeout):
        end=time.monotonic()+timeout;data=bytearray()
        while time.monotonic()<end:
            data.extend(s.read(4096))
            if re.search(rb'(?:Zynq[>#]|zynq-uboot>)\s*$',data):return bytes(data)
        raise ValueError('U-Boot prompt not confirmed; no next command sent')
    try:
        s.open();s.write(b'\r');read_prompt(3);s.write(b'version\r');v=read_prompt(3)
        if b'U-Boot ' not in v:raise ValueError('U-Boot identity absent')
        for c in commands:
            s.write((c+'\r').encode());s.flush()
            if c.startswith('bootm'):break
            reply=read_prompt(120)
            if any(e in reply for e in [b'ERROR',b'Bad ',b'Unknown command',b'File not found']):raise ValueError(reply.decode(errors='replace'))
            if c.startswith('iminfo') and not any(x in reply for x in [b'sha256+',b'Checksum ... OK',b'Verifying Checksum ... OK']):raise ValueError('image verification success not seen')
        print('RAM boot command sent; verify UART/Linux before applying NAND firmware')
    finally:s.close();lock.close()
    return 0
