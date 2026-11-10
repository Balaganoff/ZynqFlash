"""Explicit local peripheral actions; unqualified physical routes fail closed."""
from __future__ import annotations
import sys
from pathlib import Path

_ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(_ROOT / "hardware-services"))
from zynqplatform.backends import LinuxBackend, MockBackend
from .registry import boards


def _policy(board_id):
    profile = boards().get(board_id)
    if profile is None:
        raise ValueError(f"unknown board profile: {board_id}")
    result = {"gpio": {}, "i2c": {}, "spi": {}, "uart": {}}
    for resource in profile["resources"].values():
        if resource.get("state") != "available":
            continue
        for section in result:
            entry = resource.get(section)
            if entry and entry.get("id") is not None:
                result[section][str(entry["id"])] = {"enabled": True, **entry}
    return result


def _triple(value, *, write=False):
    parts = value.split(":")
    if (write and len(parts) != 4) or (not write and len(parts) not in (3, 4)):
        raise ValueError("expected BUS:ADDRESS:REGISTER:HEXDATA" if write else "expected BUS:ADDRESS:REGISTER[:LENGTH]")
    bus, address, register = (int(part, 0) for part in parts[:3])
    if write:
        return bus, address, register, bytes.fromhex(parts[3])
    return bus, address, register, int(parts[3], 0) if len(parts) == 4 else 1


def run_action(args):
    backend = MockBackend() if args.mock else LinuxBackend(_policy(args.profile))
    if args.gpio_read is not None:
        return {"operation": "gpio-read", "value": backend.gpio_read("/dev/gpiochip0", args.gpio_read), "simulated": backend.simulated}
    if args.gpio_write is not None:
        try: line, value = args.gpio_write.split("=", 1)
        except ValueError as exc: raise ValueError("--gpio-write expects OFFSET=0|1") from exc
        value = int(value, 0)
        if value not in {0, 1}: raise ValueError("GPIO output value must be 0 or 1")
        backend.gpio_write("/dev/gpiochip0", int(line, 0), value)
        return {"operation": "gpio-write", "line": int(line, 0), "value": value, "simulated": backend.simulated}
    if args.i2c_read:
        bus, address, register, length = _triple(args.i2c_read)
        value = backend.i2c_read(bus, address, register, length)
        return {"operation": "i2c-read", "bus": bus, "address": address, "register": register, "data_hex": value.hex(), "simulated": backend.simulated}
    if args.i2c_write:
        bus, address, register, data = _triple(args.i2c_write, write=True)
        backend.i2c_write(bus, address, bytes([register]) + data)
        return {"operation": "i2c-write", "bus": bus, "address": address, "register": register, "bytes": len(data), "simulated": backend.simulated}
    if args.spi_transfer:
        if not args.device: raise ValueError("--spi-transfer requires --device /dev/spidevX.Y")
        result = backend.spi_transfer(args.device, bytes.fromhex(args.spi_transfer))
        return {"operation": "spi-transfer", "device": args.device, "received_hex": result.hex(), "simulated": backend.simulated}
    raise ValueError("no hardware action selected")
