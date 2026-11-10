#!/usr/bin/env python3
import json
import socket
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "/run/zynqplatform.sock"
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
    client.connect(path)
    client.sendall(b'{"command":"status"}')
    print(json.dumps(json.loads(client.recv(16384)), indent=2))
