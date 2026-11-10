"""Read-only local Unix-socket daemon; no network listener or pin writes."""
from __future__ import annotations
import json
import os
import socket
from pathlib import Path
from .status import system_status

SOCKET = Path(os.environ.get("ZYNQPLATFORM_SOCKET", "/run/zynqplatform.sock"))


def serve(path=SOCKET):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    os.chmod(path, 0o660)
    server.listen(8)
    try:
        while True:
            conn, _ = server.accept()
            with conn:
                request = conn.recv(4096).decode("utf-8", "replace").strip()
                command = json.loads(request or "{}")
                if command.get("command") != "status":
                    response = {"error": "only read-only status is available"}
                else:
                    response = system_status()
                conn.sendall((json.dumps(response) + "\n").encode())
    finally:
        server.close()
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    serve()
