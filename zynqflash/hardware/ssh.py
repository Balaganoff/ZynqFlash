"""Strict SSH transport. Binary streams never pass through a text decoder."""
from __future__ import annotations
import ipaddress
import json
import socket
import subprocess
from pathlib import Path

class TransportError(RuntimeError):
    pass

class SSH:
    def __init__(self, target, known_hosts=None, identity=None, policy=None):
        if not target or target.startswith('-') or any(c in target for c in '\n\r\x00'):
            raise TransportError('invalid SSH target')
        self.known_hosts=known_hosts
        self.identity=identity
        self.target = target if '@' in target else 'root@' + target
        self.host = self.target.rsplit('@', 1)[-1]
        self.base = ['ssh', '-F', '/dev/null', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                     '-o', 'UpdateHostKeys=no', '-o', 'ConnectTimeout=8', '-o', 'ServerAliveInterval=10']
        if known_hosts: self.base += ['-o', 'UserKnownHostsFile=' + str(known_hosts)]
        if identity: self.base += ['-i', str(identity), '-o', 'IdentitiesOnly=yes']
        self.policy = policy or Path.home()/'.config/zynqflash/targets.json'

    def guard_write(self):
        protected = {'192.168.1.53'}  # laboratory reference; overridable only by policy data
        packaged = Path(__file__).parents[1]/'data/target-policy.json'
        if packaged.exists(): protected = set(json.loads(packaged.read_text())['read_only_targets'])
        if Path(self.policy).exists(): protected |= set(json.loads(Path(self.policy).read_text()).get('read_only_targets', []))
        try: addresses = {a[4][0] for a in socket.getaddrinfo(self.host, None)}
        except socket.gaierror as exc: raise TransportError(f'cannot resolve target: {exc}') from exc
        if self.host in protected or addresses & protected:
            raise TransportError('target is a protected read-only reference; no mutation sent')

    def run(self, script, *, timeout=60, mutate=False, check=True):
        if mutate: self.guard_write()
        p = subprocess.run(self.base + [self.target, script], capture_output=True, text=True, timeout=timeout)
        if check and p.returncode: raise TransportError(f'SSH exit {p.returncode}: {p.stderr.strip()} {p.stdout[-1000:]}')
        return p.stdout

    def download(self, script, destination, *, timeout=1800):
        destination = Path(destination)
        with destination.open('xb') as out, destination.with_suffix(destination.suffix+'.stderr').open('w') as err:
            p = subprocess.run(self.base + [self.target, script], stdout=out, stderr=err, timeout=timeout)
        if p.returncode: raise TransportError(f'download failed ({p.returncode}); partial retained: {destination}')

    def upload(self, source, destination):
        import shlex
        self.guard_write()
        with Path(source).open('rb') as inp:
            p = subprocess.run(self.base+[self.target, 'umask 077; cat > '+shlex.quote(str(destination))], stdin=inp, capture_output=True)
        if p.returncode: raise TransportError(p.stderr.decode(errors='replace'))
