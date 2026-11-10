from __future__ import annotations
import json
import socket
import fcntl
import struct
from pathlib import Path


def system_status(profile="home", frequency_hz=None, signal_dbfs=None, errors=None):
    addresses = []
    try:
        for interface in Path("/sys/class/net").iterdir():
            if interface.name == "lo":
                continue
            request = struct.pack("256s", interface.name[:15].encode())
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                response = fcntl.ioctl(probe.fileno(), 0x8915, request)
            addresses.append(socket.inet_ntoa(response[20:24]))
    except (OSError, FileNotFoundError):
        addresses = []
    try:
        uptime = float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        uptime = None
    return {"hostname": socket.gethostname(), "ipv4": addresses, "uptime_seconds": uptime,
            "profile": profile, "frequency_hz": frequency_hz, "signal_dbfs": signal_dbfs,
            "errors": list(errors or []), "physical_signal_measurement": signal_dbfs is not None}
