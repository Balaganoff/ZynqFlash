"""Original U-Boot RAM loading over exclusive UART; never sends NAND writes."""
from __future__ import annotations
import binascii
import fcntl
import re
import subprocess
import time
import secrets
import shlex
import base64
import zlib
from pathlib import Path

PROMPT=re.compile(rb'(?:^|[\r\n])\s*(?:Zynq(?:MP)?\s*[>#]|zynq-uboot>|=>)\s*$',re.I)
SOH,STX,EOT,ACK,NAK,CRC,CAN=1,2,4,6,21,67,24
class BootstrapError(RuntimeError):pass

def packet(start,number,data):
    crc=binascii.crc_hqx(data,0)
    return bytes([start,number&255,255-(number&255)])+data+crc.to_bytes(2,'big')

class Bootloader:
    def __init__(self,port,settings,log):
        self.port=str(Path(port).resolve(strict=True));self.settings=settings;self.log_path=Path(log)
        self.serial=None;self.lock=None;self.raw=None
    def __enter__(self):
        self.lock=open('/tmp/websdr-uart-'+Path(self.port).name+'.lock','a')
        fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        p=subprocess.run(['fuser',self.port],capture_output=True,text=True)
        if p.returncode not in [0,1] or p.stdout.strip():raise BootstrapError('UART has another owner: '+p.stdout)
        import serial
        self.serial=serial.Serial(port=None,baudrate=self.settings['initial_baud'],timeout=.05,write_timeout=10,exclusive=True,rtscts=False,dsrdtr=False)
        self.serial.dtr=False;self.serial.rts=False;self.serial.port=self.port;self.serial.open()
        self.log_path.parent.mkdir(parents=True,exist_ok=True);self.raw=self.log_path.open('ab',buffering=0)
        return self
    def __exit__(self,*_):
        if self.serial:self.serial.close()
        if self.raw:self.raw.close()
        if self.lock:self.lock.close()
    def read(self,n=4096):
        b=self.serial.read(n)
        if b:self.raw.write(b)
        return b
    def send(self,data):self.serial.write(data);self.serial.flush()
    def until(self,predicate,timeout):
        end=time.monotonic()+timeout;buf=bytearray()
        while time.monotonic()<end:
            buf.extend(self.read())
            if len(buf)>1048576:del buf[:-65536]
            if predicate(bytes(buf)):return bytes(buf)
        raise BootstrapError('UART response timeout; inspect '+str(self.log_path))
    def stop_autoboot(self,reboot=None,timeout=90):
        if reboot:reboot()
        else:self.send(b'\r')
        end=time.monotonic()+timeout;buf=bytearray();interrupted=False
        while time.monotonic()<end:
            buf.extend(self.read())
            if PROMPT.search(buf):return bytes(buf)
            if not interrupted and (b'Hit any key' in buf or b'Autobooting in' in buf):
                self.send(b'\x03');interrupted=True
            if len(buf)>65536:del buf[:-8192]
        raise BootstrapError('U-Boot not reached. No NAND write sent. Reset/power control may require the owner.')
    def command(self,text,timeout=5):
        if any(c in text for c in '\n\r\x00'):raise BootstrapError('invalid U-Boot command')
        self.send(text.encode()+b'\r')
        out=self.until(lambda b:bool(PROMPT.search(b)),timeout)
        if any(x in out for x in [b'Unknown command',b'ERROR:',b'Bad Magic',b'Bad Data CRC',b'Bad hash',b'Unsupported hash algorithm']):raise BootstrapError(out.decode(errors='replace'))
        return out.decode(errors='replace')
    def control(self,timeout=10):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            b=self.read(1)
            if b and b[0] in [ACK,NAK,CRC,CAN]:return b[0]
        raise BootstrapError('YMODEM control timeout')
    def frame(self,data):
        for _ in range(10):
            self.send(data);c=self.control()
            if c==ACK:return
            if c==CAN:raise BootstrapError('U-Boot cancelled YMODEM')
        raise BootstrapError('YMODEM retry limit exceeded')
    def load_chunk(self,data,address,baud):
        self.send(f'loady {address:#x} {baud}\r'.encode())
        if baud!=self.settings['initial_baud']:
            self.until(lambda b:bool(re.search(rb'press\s+ENTER',b,re.I)),8)
            self.serial.baudrate=baud;self.send(b'\r')
        if self.control(15)!=CRC:raise BootstrapError('YMODEM CRC request missing')
        header=(b'zynqflash.bin\0'+str(len(data)).encode()+b'\0').ljust(128,b'\0')
        self.frame(packet(SOH,0,header))
        while True:
            c=self.control(15)
            if c==CRC:break
            if c!=ACK:raise BootstrapError('YMODEM header rejected')
        for i,start in enumerate(range(0,len(data),1024),1):
            self.frame(packet(STX,i,data[start:start+1024].ljust(1024,b'\x1a')))
        self.send(bytes([EOT]));c=self.control()
        if c==NAK:self.send(bytes([EOT]));c=self.control()
        if c!=ACK:raise BootstrapError('YMODEM EOT not acknowledged')
        end=time.monotonic()+2
        while time.monotonic()<end:
            try:c=self.control(max(.1,end-time.monotonic()))
            except BootstrapError:break
            if c==CRC:self.frame(packet(SOH,0,bytes(128)));break
            if c==CAN:raise BootstrapError('YMODEM cancelled at end')
        self.serial.baudrate=self.settings['initial_baud'];self.send(b'\r')
        self.until(lambda b:bool(PROMPT.search(b)),5)
    def reboot_stock(self, password):
        """Authenticate on the current factory console solely to request reboot."""
        if password is not None and any(ord(c)<32 or ord(c)==127 for c in password):
            raise BootstrapError('factory console password contains terminal control characters')
        saved=self.raw
        self.raw=open('/dev/null','wb')
        try:
            self.send(b'\r')
            out=self.until(lambda b: bool(PROMPT.search(b)) or b'login:' in b or bool(re.search(rb'[#] ?$',b)),10)
            if PROMPT.search(out):
                self.send(b'\r')
                return
            if b'login:' in out:
                self.send(b'root\r')
                out=self.until(lambda b:b'Password:' in b or bool(re.search(rb'[#] ?$',b)),10)
                if b'Password:' in out:
                    if password is None:raise BootstrapError('factory console requires credentials or a physical reset')
                    self.send(password.encode()+b'\r')
                    out=self.until(lambda b:b'Login incorrect' in b or bool(re.search(rb'[#] ?$',b)),15)
                    if b'Login incorrect' in out:raise BootstrapError('factory console authentication failed')
            self.send(b'stty -echo\r')
            self.until(lambda b:bool(re.search(rb'[#] ?$',b)),5)
            evidence=self.shell("""printf 'kernel|'; uname -r
awk '$2=="/" {print "root|" $1 "|" $3}' /proc/mounts
printf 'os|'; sed -n '/^ID=/p' /etc/os-release
if [ -x /usr/bin/bmminer ]; then printf 'miner|present\\n'; fi""")
            self.source_evidence=[line.strip() for line in evidence.splitlines() if line.startswith(('kernel|','root|','os|','miner|'))]
            self.send(b'reboot\r')
        finally:
            self.raw.close();self.raw=saved

    def inventory(self):
        """Bound loading to measured usable DRAM and this qualified bootloader."""
        version = self.command('version')
        if self.settings['factory_uboot'] not in version:
            raise BootstrapError('unqualified U-Boot version; no RAM image sent')
        dram = self.command('bdinfo')
        start = re.search(r'-> start\s*=\s*(0x[0-9a-f]+)', dram, re.I)
        size = re.search(r'-> size\s*=\s*(0x[0-9a-f]+)', dram, re.I)
        if not start or not size or int(start[1], 16) != 0:
            raise BootstrapError('cannot establish RAM bank bounds')
        self.usable_ram = int(size[1], 16)
        if self.usable_ram != self.settings['usable_dram_bytes']:
            raise BootstrapError('measured usable DRAM differs from profile')
        nand = self.command('nand info')
        geometry=self.settings['nand_geometry']
        for label, expected in [('Page size',geometry['page_bytes']),('OOB size',geometry['oob_bytes']),('Erase size',geometry['eraseblock_bytes'])]:
            value = re.search(re.escape(label) + r'\s+(\d+)', nand)
            if not value or int(value[1]) != expected:
                raise BootstrapError('NAND geometry mismatch: ' + label)
        value = self.command(f"md.l {self.settings['ps_idcode_address']:#x} 1")
        match = re.search(r':\s*([0-9a-f]{8})', value, re.I)
        if not match or int(match[1],16) & self.settings['ps_device_mask'] != self.settings['ps_device_value']:
            raise BootstrapError('PS device ID does not match profile')
        return {'version': version, 'dram': dram, 'nand': nand, 'ps_idcode': match[1]}

    def shell(self, script, timeout=30, sensitive=False):
        """Execute in an already authenticated maintenance shell, with echo off."""
        token = 'ZF_DONE_' + secrets.token_hex(12)
        encoded = base64.b64encode(script.encode()).decode()
        command = "printf %s " + shlex.quote(encoded) + " | base64 -d | sh; rc=$?; printf '\\n" + token + ":%s\\n' \"$rc\""
        saved = self.raw
        if sensitive:
            self.raw = open('/dev/null', 'wb')
        try:
            self.send(command.encode() + b'\r')
            out = self.until(lambda b: re.search(rb'[\r\n]' + token.encode() + rb':\d+[\r\n]', b) is not None, timeout)
        finally:
            if sensitive:
                self.raw.close()
                self.raw = saved
        match = re.search(rb'[\r\n]' + token.encode() + rb':(\d+)', out)
        if int(match[1]):
            raise BootstrapError('maintenance command failed; status ' + match[1].decode())
        return out.decode(errors='replace')

    def load_ram(self,path,progress=None):
        self.inventory()
        data=Path(path).read_bytes();dest=self.settings['fit_address'];tmp=self.settings['temporary_address'];chunk=self.settings['chunk_bytes']
        if dest+len(data)>self.usable_ram or tmp+chunk>self.usable_ram or not(tmp+chunk<=dest or tmp>=dest+len(data)):raise BootstrapError('RAM buffers outside profile bounds or overlapping')
        for start in range(0,len(data),chunk):
            part=data[start:start+chunk];self.load_chunk(part,tmp,self.settings['transfer_baud'])
            out=self.command(f'crc32 {tmp:#x} {len(part):#x}')
            m=re.search(r'==>\s*([0-9a-fA-F]{8})',out)
            if not m or int(m.group(1),16)!=zlib.crc32(part):raise BootstrapError('RAM chunk CRC mismatch')
            self.command(f'cp.b {tmp:#x} {dest+start:#x} {len(part):#x}')
            if progress:progress(min(start+len(part),len(data)),len(data))
        out=self.command(f'crc32 {dest:#x} {len(data):#x}')
        m=re.search(r'==>\s*([0-9a-fA-F]{8})',out)
        if not m or int(m.group(1),16)!=zlib.crc32(data):raise BootstrapError('complete RAM image CRC mismatch')
        return dest
    def boot_fit(self,address):
        out=self.command(f'iminfo {address:#x}',timeout=15)
        if 'FIT' not in out or len(re.findall(r'(?:sha1|sha256)\+',out))!=3:raise BootstrapError('FIT/hash verification not confirmed')
        self.command('setenv bootargs console=ttyPS0,115200 root=/dev/ram0 rdinit=/init')
        self.send(f'bootm {address:#x}\r'.encode())
