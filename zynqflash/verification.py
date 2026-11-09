"""Runtime HTTP and RFC 6455 WebSocket verification without browser dependencies."""
from __future__ import annotations
import base64
import hashlib
import os
import socket
import struct
import time
import urllib.request

GUID='258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
def websocket(host,port,path,*,timeout=5):
    key=base64.b64encode(os.urandom(16)).decode()
    with socket.create_connection((host,port),timeout) as s:
        s.settimeout(timeout)
        request=(f'GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode()
        s.sendall(request);data=bytearray()
        while b'\r\n\r\n' not in data:
            chunk=s.recv(4096)
            if not chunk or len(data)>16384:raise ValueError('incomplete or oversized WebSocket upgrade')
            data.extend(chunk)
        header=bytes(data).split(b'\r\n\r\n',1)[0].decode('latin1').split('\r\n')
        if len(header[0].split())<2 or header[0].split()[1]!='101':raise ValueError('WebSocket upgrade rejected: '+header[0])
        fields=dict(line.split(':',1) for line in header[1:] if ':' in line)
        fields={k.strip().lower():v.strip() for k,v in fields.items()}
        expected=base64.b64encode(hashlib.sha1((key+GUID).encode()).digest()).decode()
        if fields.get('sec-websocket-accept')!=expected or fields.get('upgrade','').lower()!='websocket':raise ValueError('invalid WebSocket accept response')
        payload=struct.pack('!H',1000);mask=os.urandom(4)
        s.sendall(b'\x88\x82'+mask+bytes(x^mask[i%4] for i,x in enumerate(payload)))
        return {'status':101,'accept_verified':True}

def web_services(host,port=8073):
    result={'http':{},'websocket':{}}
    for path in ['/','/admin']:
        with urllib.request.urlopen(f'http://{host}:{port}{path}',timeout=5) as r:
            if r.status!=200:raise ValueError('HTTP verification failed for '+path)
            result['http'][path]=r.status
    stamp=str(time.time_ns())
    for stream in ['SND','W/F','admin']:
        result['websocket'][stream]=websocket(host,port,f'/kiwi/{stamp}/{stream}')
    return result
