import base64,hashlib,os,socket,struct,time,json,re,getpass,urllib.parse,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from zynqflash.hardware.ssh import SSH
class WS:
 def __init__(self,host,port):
  self.s=socket.create_connection((host,port),5);self.s.settimeout(5);self.buf=b''
  key=base64.b64encode(os.urandom(16)).decode();path=f'/kiwi/{time.time_ns()}/admin'
  self.s.sendall((f'GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
  while b'\r\n\r\n' not in self.buf:
   chunk=self.s.recv(4096)
   if not chunk or len(self.buf)>16384:raise EOFError('Invalid WebSocket handshake')
   self.buf+=chunk
  header,self.buf=self.buf.split(b'\r\n\r\n',1)
  assert b' 101 ' in header
  assert base64.b64encode(hashlib.sha1((key+'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest()) in header
 def take(self,n):
  while len(self.buf)<n:
   x=self.s.recv(max(4096,n-len(self.buf)))
   if not x:raise EOFError('WS closed')
   self.buf+=x
  x,self.buf=self.buf[:n],self.buf[n:];return x
 def send(self,text,op=1):
  b=text.encode() if isinstance(text,str) else text;m=os.urandom(4);n=len(b)
  h=bytes([128|op,128|(n if n<126 else 126 if n<65536 else 127)])
  if n>=126:h+=struct.pack('!H' if n<65536 else '!Q',n)
  self.s.sendall(h+m+bytes(v^m[i%4] for i,v in enumerate(b)))
 def recv(self):
  h=self.take(2);op=h[0]&15;n=h[1]&127
  if n==126:n=struct.unpack('!H',self.take(2))[0]
  if n==127:n=struct.unpack('!Q',self.take(8))[0]
  if n>2**20:raise ValueError('oversize frame')
  mask=self.take(4) if h[1]&128 else None;b=self.take(n)
  if mask:b=bytes(v^mask[i%4] for i,v in enumerate(b))
  if op==9:self.send(b,10);return ''
  if op==8:raise EOFError('WS close frame')
  return b.decode(errors='replace')
 def auth(self,password):
  self.send('SET auth t=admin p='+(urllib.parse.quote(password,safe='') if password else '#'))
  end=time.monotonic()+15
  while time.monotonic()<end:
   msg=self.recv();m=re.search(r'\bbadp=(\d+)',msg)
   if m:return int(m.group(1))
  raise TimeoutError('admin auth response absent')
if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser(description='Physical admin WebSocket config persistence probe; private snapshot stays local')
 p.add_argument('--target',required=True);p.add_argument('--known-hosts');p.add_argument('--identity');p.add_argument('--port',type=int,default=8073)
 p.add_argument('--snapshot',type=Path,default=Path('backups/stage14/admin-config-private.json'))
 p.add_argument('--restore',action='store_true');p.add_argument('--name',default='ZynqFlash-Stage14-Persistence')
 a=p.parse_args();s=SSH(a.target,a.known_hosts,a.identity);s.guard_write()
 if a.restore:
  saved=json.loads(a.snapshot.read_text())
  if saved['target']!=s.target:raise SystemExit('Snapshot target mismatch')
  d=saved['config']
 else:
  if a.snapshot.exists():raise SystemExit('Snapshot already exists; preserve it or select a new path')
  d=json.loads(s.run('cat /etc/websdr/websdr.json'))
  a.snapshot.parent.mkdir(parents=True,exist_ok=True)
  with a.snapshot.open('x') as f:json.dump({'target':s.target,'config':d},f)
  a.snapshot.chmod(0o600);d['rx_name']=a.name
 expected=d.get('rx_name');w=WS(s.host,a.port);code=w.auth('')
 if code:code=w.auth(getpass.getpass('WebSDR Admin password: '))
 if code:raise SystemExit('Admin authentication failed; no settings changed')
 encoded=urllib.parse.quote(json.dumps(d,separators=(',',':')),safe='')
 chunks=[encoded[i:i+3000] for i in range(0,len(encoded),3000)]
 for part in chunks[:-1]:w.send('SET save_cfg_frag=0 '+part)
 w.send('SET save_cfg=0 '+chunks[-1]);end=time.monotonic()+15
 while time.monotonic()<end:
  time.sleep(.5)
  current=json.loads(s.run('cat /etc/websdr/websdr.json'))
  if current.get('rx_name')==expected:print('ADMIN_WS_CONFIG_SAVE_VERIFIED');break
 else:raise SystemExit('Configuration save not observed')
 s.run('sync',mutate=True);w.send(struct.pack('!H',1000),8);w.s.close()
