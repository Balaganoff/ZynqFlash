"""Small deterministic protocol fixtures used by offline tests only."""
from __future__ import annotations

import re


class FakeUart:
    """UART transcript fixture; it never opens a serial port."""

    def __init__(self, transcript: bytes):
        self._rx = bytearray(transcript)
        self.tx = bytearray()
        self.closed = False

    def read(self, size: int = 1) -> bytes:
        if self.closed:
            raise RuntimeError("fake UART is closed")
        size = max(0, size)
        out = bytes(self._rx[:size])
        del self._rx[:size]
        return out

    def write(self, data: bytes) -> int:
        if self.closed:
            raise RuntimeError("fake UART is closed")
        self.tx.extend(data)
        return len(data)

    def close(self) -> None:
        self.closed = True


def parse_uboot_identity(transcript: bytes | str) -> dict[str, str | bool | None]:
    """Extract a U-Boot version/prompt from bounded captured console bytes."""
    text = transcript.decode("utf-8", errors="replace") if isinstance(transcript, bytes) else transcript
    version = re.search(r"U-Boot\s+([0-9][^\s,]*)", text)
    prompt = bool(re.search(r"(?:^|[\r\n])\s*(?:Zynq(?:MP)?\s*>|=>)\s*$", text))
    return {"uboot_version": version.group(1) if version else None, "prompt_seen": prompt}
