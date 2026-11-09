"""Exclusive UART access with an allowlisted, read-only U-Boot console.

The module never logs traffic and refuses to issue commands unless the console
has produced a recognized U-Boot prompt. It is intentionally not an auth or
recovery bypass.
"""
from __future__ import annotations

import fcntl
from pathlib import Path
import re
import subprocess
import time
from typing import Iterable


class UartError(RuntimeError):
    pass


PROMPT = re.compile(rb"(?:^|[\r\n])\s*(?:Zynq(?:MP)?\s*>|=>)\s*$")
READ_ONLY_COMMANDS = ("version", "bdinfo", "printenv bootcmd boot_targets")
_ENV_ALLOWLIST = {"bootcmd", "boot_targets"}


def validate_readonly_command(command: str) -> str:
    command = " ".join(command.split())
    if command in {"version", "bdinfo"}:
        return command
    parts = command.split()
    if len(parts) >= 2 and parts[0] == "printenv" and set(parts[1:]) <= _ENV_ALLOWLIST:
        return command
    raise UartError("command is not in the read-only U-Boot allowlist")


class UartConsole:
    """Open one serial client and run bounded read-only U-Boot queries."""

    def __init__(self, port: str, baud: int = 115200, timeout: float = 2.0,
                 serial_factory=None, lock_dir: str | Path = "/tmp"):
        self.port = str(Path(port).resolve())
        self.baud = baud
        self.timeout = timeout
        self._factory = serial_factory
        self._lock_dir = Path(lock_dir)
        self._lock = None
        self._serial = None
        self._prompt_seen = False

    def __enter__(self):
        self._lock_dir.mkdir(parents=True, exist_ok=True)
        lock_path = self._lock_dir / f"zynqflash-{Path(self.port).name}.lock"
        self._lock = lock_path.open("a")
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            self._lock.close()
            raise UartError(f"UART already locked: {self.port}") from exc
        owners = subprocess.run(["fuser", self.port], capture_output=True, text=True)
        if owners.returncode not in (0, 1) or owners.stdout.strip():
            self.__exit__(None, None, None)
            raise UartError(f"UART has another owner or ownership cannot be verified: {self.port}")
        factory = self._factory
        if factory is None:
            try:
                import serial
            except ImportError as exc:
                self.__exit__(None, None, None)
                raise UartError("install the optional 'hardware' extra (pyserial) to use UART") from exc
            factory = serial.Serial
        try:
            self._serial = factory(port=self.port, baudrate=self.baud, bytesize=8,
                                   parity="N", stopbits=1, timeout=0.05,
                                   exclusive=True, rtscts=False, dsrdtr=False)
        except Exception:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._serial is not None:
            self._serial.close()
            self._serial = None
        if self._lock is not None:
            fcntl.flock(self._lock, fcntl.LOCK_UN)
            self._lock.close()
            self._lock = None

    def _read_until_prompt(self, timeout: float) -> bytes:
        if self._serial is None:
            raise UartError("UART is not open")
        deadline = time.monotonic() + timeout
        output = bytearray()
        while time.monotonic() < deadline and len(output) < 65536:
            chunk = self._serial.read(min(1024, 65536 - len(output)))
            if chunk:
                output.extend(chunk)
                if PROMPT.search(bytes(output[-512:])):
                    self._prompt_seen = True
                    return bytes(output)
        return bytes(output)

    def probe(self) -> bytes:
        """Send a single CR and return bounded console output, without auth."""
        if self._serial is None:
            raise UartError("UART is not open")
        self._serial.write(b"\r")
        self._serial.flush()
        return self._read_until_prompt(self.timeout)

    def command(self, command: str) -> bytes:
        command = validate_readonly_command(command)
        if not self._prompt_seen:
            raise UartError("no verified U-Boot prompt; command was not sent")
        self._serial.write(command.encode("ascii") + b"\r")
        self._serial.flush()
        return self._read_until_prompt(self.timeout)

    def audit(self, commands: Iterable[str] = READ_ONLY_COMMANDS) -> dict[str, bytes]:
        initial = self.probe()
        if not self._prompt_seen:
            raise UartError("U-Boot prompt not detected; no audit commands were sent")
        return {validate_readonly_command(cmd): self.command(cmd) for cmd in commands}
