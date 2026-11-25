"""Validated, rollback-protected IPv4 configuration for ZynqFlash targets."""
from __future__ import annotations

import concurrent.futures
import ipaddress
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import tempfile
import time


DEFAULT_UART = '/dev/serial/by-id/usb-FTDI_FT232R_USB_UART_A5069RR4-if00-port0'


def validate_config(mode, hostname='zynqflash', address=None, prefix=None, gateway=None, dns=None):
    if mode not in {'dhcp', 'static'}:
        raise ValueError('network mode must be dhcp or static')
    if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', hostname):
        raise ValueError('hostname must be 1–63 letters, digits, or interior hyphens')
    config = {'mode': mode, 'hostname': hostname}
    if mode == 'dhcp':
        return config
    if address is None or prefix is None:
        raise ValueError('static mode requires --address and --prefix')
    interface = ipaddress.IPv4Interface(f'{address}/{prefix}')
    if interface.ip.is_loopback or interface.ip.is_multicast or interface.ip.is_unspecified:
        raise ValueError('static address must be a usable unicast IPv4 address')
    config.update(address=str(interface.ip), prefix=interface.network.prefixlen,
                  netmask=str(interface.netmask))
    if gateway:
        gw = ipaddress.IPv4Address(gateway)
        if gw not in interface.network or gw == interface.ip:
            raise ValueError('gateway must be a different address in the configured subnet')
        config['gateway'] = str(gw)
    dns_list = []
    if dns:
        for value in dns.split(','):
            ip = str(ipaddress.IPv4Address(value.strip()))
            if ip not in dns_list:
                dns_list.append(ip)
    config['dns'] = dns_list
    return config


def config_text(config):
    """Serialize a validated configuration as a strict flat key/value file."""
    lines = [f"MODE={config['mode']}", f"HOSTNAME={config['hostname']}"]
    if config['mode'] == 'static':
        lines += [f"ADDRESS={config['address']}", f"PREFIX={config['prefix']}",
                  f"NETMASK={config['netmask']}", f"GATEWAY={config.get('gateway', '')}",
                  f"DNS={','.join(config.get('dns', []))}"]
    return '\n'.join(lines) + '\n'


def check_uart(port=DEFAULT_UART):
    """Confirm the declared recovery serial device is a usable character device."""
    path = Path(port)
    if not path.exists() or not path.is_char_device():
        raise ValueError(f'UART recovery path is unavailable: {port}')
    try:
        fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        os.close(fd)
    except OSError as exc:
        raise ValueError(f'UART recovery path cannot be opened: {port}: {exc}') from exc
    return {'path': str(path), 'opened': True, 'baud': 115200, 'format': '8N1'}


def remote_state(ssh):
    script = r'''printf 'HOSTNAME='; hostname
printf 'IFCONFIG_BEGIN\n'; ifconfig eth0 2>&1; printf 'IFCONFIG_END\n'
printf 'ROUTE_BEGIN\n'; route -n 2>&1; printf 'ROUTE_END\n'
printf 'RESOLV_BEGIN\n'; cat /etc/resolv.conf 2>/dev/null; printf 'RESOLV_END\n'
printf 'UDHCPC=%s\n' "$(pidof udhcpc 2>/dev/null || true)"
printf 'PERSISTED_BEGIN\n'; cat /data/config/zynqflash/network.conf 2>/dev/null || true; printf 'PERSISTED_END\n'
printf 'MAC='; cat /sys/class/net/eth0/address 2>/dev/null
'''
    return ssh.run(script)


def report_state(raw):
    def section(name):
        match = re.search(rf'{name}_BEGIN\n(.*?)\n{name}_END', raw, re.S)
        return match.group(1).strip() if match else ''
    iface = section('IFCONFIG')
    route = section('ROUTE')
    resolv = section('RESOLV')
    address_match = re.search(r'inet addr:([0-9.]+).*?Mask:([0-9.]+)', iface, re.S)
    if not address_match:
        address_match = re.search(r'inet\s+([0-9.]+).*?netmask\s+([0-9.]+)', iface, re.S)
    default = re.search(r'^0\.0\.0\.0\s+([0-9.]+)', route, re.M)
    dns = re.findall(r'^nameserver\s+([0-9.]+)', resolv, re.M)
    host_match = re.search(r'^HOSTNAME=(.*)$', raw, re.M)
    pid_match = re.search(r'^UDHCPC=(.*)$', raw, re.M)
    http_match = re.search(r'^WEBSDR_HTTP=(.*)$', raw, re.M)
    return {
        'hostname': host_match.group(1).strip() if host_match else None,
        'ipv4': address_match.group(1) if address_match else None,
        'netmask': address_match.group(2) if address_match else None,
        'default_gateway': default.group(1) if default else None,
        'default_route': bool(default), 'dns_servers': dns,
        'udhcpc_pid': pid_match.group(1).strip() if pid_match else '',
        'persisted_config': section('PERSISTED'),
        'websdr_http': http_match.group(1).strip() if http_match else None,
    }


def host_subnet_for(target):
    route = subprocess.run(['ip', '-o', '-4', 'route', 'get', target], capture_output=True, text=True)
    if route.returncode:
        raise ValueError('cannot determine host subnet for safe network change')
    fields = route.stdout.split()
    dev = fields[fields.index('dev') + 1]
    addr = subprocess.run(['ip', '-o', '-4', 'addr', 'show', 'dev', dev], capture_output=True, text=True)
    match = re.search(r'\binet\s+(\S+)', addr.stdout)
    if not match:
        raise ValueError('host interface has no IPv4 subnet')
    return ipaddress.ip_interface(match.group(1)).network


def stage_remote(ssh, config, transaction, rollback_seconds=150):
    if not re.fullmatch(r'[0-9a-f]{16}', transaction):
        raise ValueError('invalid network transaction id')
    if not 60 <= rollback_seconds <= 600:
        raise ValueError('rollback window must be between 60 and 600 seconds')
    content = config_text(config)
    d = f'/data/config/zynqflash/network-transactions/{transaction}'
    quoted_content = shlex.quote(content)
    qdir = shlex.quote(d)
    script = f'''set -eu
mkdir -p {qdir} /data/config/zynqflash
cp -p /etc/network/interfaces {qdir}/interfaces.before
if [ -e /etc/hostname ]; then cp -p /etc/hostname {qdir}/hostname.before; else : >{qdir}/hostname.was-absent; fi
if [ -e /etc/resolv.conf ]; then cp -p /etc/resolv.conf {qdir}/resolv.before; else : >{qdir}/resolv.was-absent; fi
if [ -f /data/config/zynqflash/network.conf ]; then cp -p /data/config/zynqflash/network.conf {qdir}/network.before; else : >{qdir}/network.was-absent; fi
printf %s {quoted_content} >{qdir}/network.next
cp {qdir}/network.next /data/config/zynqflash/network.conf.tmp
mv /data/config/zynqflash/network.conf.tmp /data/config/zynqflash/network.conf
: >{qdir}/pending
nohup sh -c 'sleep {rollback_seconds}; if [ -f {qdir}/pending ]; then \
  if [ -f {qdir}/network.was-absent ]; then rm -f /data/config/zynqflash/network.conf; else cp {qdir}/network.before /data/config/zynqflash/network.conf; fi; \
  cp {qdir}/interfaces.before /etc/network/interfaces; \
  if [ -f {qdir}/hostname.was-absent ]; then rm -f /etc/hostname; else [ ! -f {qdir}/hostname.before ] || cp {qdir}/hostname.before /etc/hostname; fi; \
  if [ -f {qdir}/resolv.was-absent ]; then rm -f /etc/resolv.conf; else [ ! -f {qdir}/resolv.before ] || cp {qdir}/resolv.before /etc/resolv.conf; fi; \
  killall udhcpc 2>/dev/null || true; rm -f /var/run/udhcpc.eth0.pid; \
  /etc/init.d/S39network-config start >/dev/null 2>&1 || true; \
  /etc/init.d/S40network restart >/dev/null 2>&1 || true; \
  rm -f {qdir}/pending; echo automatic-rollback >>/tmp/zynqflash-network.log; \
fi' </dev/null >/tmp/zynqflash-network-rollback.log 2>&1 &
nohup sh -c 'sleep 2; killall udhcpc 2>/dev/null || true; rm -f /var/run/udhcpc.eth0.pid; /etc/init.d/S39network-config apply-pending; /etc/init.d/S40network restart' </dev/null >/tmp/zynqflash-network-apply.log 2>&1 &
echo TRANSACTION={transaction}
echo ROLLBACK_SECONDS={rollback_seconds}
echo MODE={config['mode']}
'''
    return ssh.run(script, mutate=True)


def confirm_remote(ssh, transaction):
    if not re.fullmatch(r'[0-9a-f]{16}', transaction):
        raise ValueError('invalid network transaction id')
    d = shlex.quote(f'/data/config/zynqflash/network-transactions/{transaction}')
    return ssh.run(f"set -eu; test -f {d}/pending; rm -f {d}/pending; : >{d}/confirmed; echo confirmed", mutate=True)


def rollback_remote(ssh, transaction):
    if not re.fullmatch(r'[0-9a-f]{16}', transaction):
        raise ValueError('invalid network transaction id')
    d = shlex.quote(f'/data/config/zynqflash/network-transactions/{transaction}')
    script = f'''set -eu
test -f {d}/pending
if [ -f {d}/network.was-absent ]; then rm -f /data/config/zynqflash/network.conf; else cp {d}/network.before /data/config/zynqflash/network.conf; fi
cp {d}/interfaces.before /etc/network/interfaces
if [ -f {d}/hostname.was-absent ]; then rm -f /etc/hostname; else [ ! -f {d}/hostname.before ] || cp {d}/hostname.before /etc/hostname; fi
if [ -f {d}/resolv.was-absent ]; then rm -f /etc/resolv.conf; else [ ! -f {d}/resolv.before ] || cp {d}/resolv.before /etc/resolv.conf; fi
killall udhcpc 2>/dev/null || true; rm -f /var/run/udhcpc.eth0.pid
rm -f {d}/pending
/etc/init.d/S39network-config start >/dev/null 2>&1 || true
/etc/init.d/S40network restart >/dev/null 2>&1 || true
echo rollback-requested
'''
    return ssh.run(script, mutate=True, check=False)


def discover_by_mac(old_target, mac, known_hosts, identity, timeout=45):
    """Find a target's new DHCP address by its previously observed MAC and pinned SSH key."""
    route = subprocess.run(['ip', '-o', '-4', 'route', 'get', old_target], capture_output=True, text=True)
    if route.returncode:
        raise RuntimeError('cannot determine host LAN route for DHCP discovery')
    fields = route.stdout.split()
    dev = fields[fields.index('dev') + 1]
    addr = subprocess.run(['ip', '-o', '-4', 'addr', 'show', 'dev', dev], capture_output=True, text=True)
    match = re.search(r'\binet\s+(\S+)', addr.stdout)
    if not match:
        raise RuntimeError(f'no IPv4 address on discovery interface {dev}')
    subnet = ipaddress.ip_interface(match.group(1)).network
    if subnet.num_addresses > 256:
        raise RuntimeError(f'automatic discovery limited to /24 or smaller; local subnet is {subnet}')
    candidates = [str(host) for host in subnet.hosts() if str(host) not in {'192.168.1.53', old_target}]
    deadline = time.monotonic() + timeout
    def ping(host):
        return subprocess.run(['ping', '-n', '-c', '1', '-W', '1', host], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    key_output = subprocess.run(['ssh-keygen', '-F', old_target, '-f', str(known_hosts)], capture_output=True, text=True)
    pinned = {(f[1], f[2]) for line in key_output.stdout.splitlines() if not line.startswith('#') and len(f := line.split()) >= 3}
    if not pinned:
        raise RuntimeError('cannot retrieve the current pinned SSH host key; automatic rollback remains armed')
    errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=64) as pool:
        while time.monotonic() < deadline:
            list(pool.map(ping, candidates))
            neigh = subprocess.run(['ip', 'neigh', 'show', 'dev', dev], capture_output=True, text=True).stdout.splitlines()
            ips = []
            for line in neigh:
                cols = line.split()
                if 'lladdr' in cols:
                    ix = cols.index('lladdr')
                    if len(cols) > ix + 1 and cols[ix + 1].lower() == mac.lower():
                        ips.append(cols[0])
            for candidate in ips:
                if time.monotonic() >= deadline: break
                scanned = subprocess.run(['ssh-keyscan', '-T', '2', '-t', 'ed25519,ecdsa,rsa', candidate], capture_output=True, text=True)
                matching = [line for line in scanned.stdout.splitlines() if len(line.split()) >= 3 and (line.split()[1], line.split()[2]) in pinned]
                if not matching:
                    errors.append(f'{candidate}: SSH host key differs from pinned key')
                    continue
                with tempfile.NamedTemporaryFile('w', delete=False) as f:
                    f.write('\n'.join(f'{candidate} {line.split()[1]} {line.split()[2]}' for line in matching) + '\n')
                    temp_hosts = Path(f.name)
                temp_hosts.chmod(0o600)
                success = False
                try:
                    from .hardware.ssh import SSH
                    ssh = SSH(candidate, temp_hosts, identity)
                    state = remote_state(ssh)
                    got_mac = re.search(r'^MAC=(\S+)', state, re.M)
                    if not got_mac or got_mac.group(1).lower() != mac.lower():
                        errors.append(f'{candidate}: MAC changed during discovery')
                        continue
                    success = True
                    return candidate, ssh, temp_hosts, state
                except Exception as exc:
                    errors.append(f'{candidate}: {exc}')
                finally:
                    if not success:
                        temp_hosts.unlink(missing_ok=True)
            time.sleep(min(3, max(0, deadline - time.monotonic())))
    raise RuntimeError(f'no authenticated lease found for board MAC {mac} on {subnet}; automatic rollback remains armed: ' + '; '.join(errors[-4:]))


def remember_new_address(root, old_target, new_target, ssh, identity, known_hosts, key_lines):
    """Keep strict host-key and SSH key access usable after DHCP changes address."""
    path = Path(root) / 'build/target-access.json'
    if path.exists():
        import json
        entries = json.loads(path.read_text())
        if old_target in entries:
            entries[new_target] = dict(entries[old_target], known_hosts=str(Path(known_hosts).resolve()),
                                       identity=str(Path(identity).resolve()))
            temp = path.with_suffix('.tmp')
            temp.write_text(json.dumps(entries, indent=2) + '\n')
            temp.chmod(0o600)
            os.replace(temp, path)
    hosts = Path(known_hosts)
    text = hosts.read_text() if hosts.exists() else ''
    with hosts.open('a') as out:
        for key_type, key_data in key_lines:
            line = f'{new_target} {key_type} {key_data}'
            if line not in text:
                out.write(line + '\n')


def pinned_keys(target, known_hosts):
    result = subprocess.run(['ssh-keygen', '-F', target, '-f', str(known_hosts)], capture_output=True, text=True)
    return {(fields[1], fields[2]) for line in result.stdout.splitlines()
            if not line.startswith('#') and len(fields := line.split()) >= 3}
