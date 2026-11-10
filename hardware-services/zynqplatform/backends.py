from __future__ import annotations


class MockBackend:
    """Deterministic backend used by tests and simulator mode."""
    simulated = True

    def __init__(self):
        self.gpio = {}
        self.i2c = {}
        self.spi = []
        self.uart = []

    def gpio_read(self, chip, line):
        return self.gpio.get((chip, line), 0)

    def gpio_write(self, chip, line, value):
        self.gpio[(chip, line)] = int(bool(value))

    def i2c_write(self, bus, address, data):
        self.i2c[(bus, address, bytes(data[:1]))] = bytes(data[1:])

    def i2c_read(self, bus, address, register, length):
        return self.i2c.get((bus, address, bytes([register])), bytes(length))[:length].ljust(length, b"\0")

    def spi_transfer(self, device, data, *, mode=0, speed_hz=500_000):
        self.spi.append((device, bytes(data), mode, speed_hz))
        return bytes(data)

    def serial_write(self, device, baud, data):
        self.uart.append((device, baud, bytes(data)))


class LinuxBackend:
    """python-periphery transport. Callers must pass an explicit resource policy."""
    simulated = False

    def __init__(self, policy):
        self.policy = policy

    def _require(self, section, key):
        value = self.policy.get(section, {}).get(key)
        if not value or not value.get("enabled", False):
            raise PermissionError(f"{section} resource {key} is not electrically qualified/enabled in this board profile")
        return value

    def gpio_read(self, chip, line):
        cfg = self._require("gpio", str(line))
        from periphery import GPIO
        with GPIO(cfg.get("chip", chip), int(line), "in") as pin:
            return pin.read()

    def gpio_write(self, chip, line, value):
        cfg = self._require("gpio", str(line))
        if not cfg.get("output", False):
            raise PermissionError(f"GPIO line {line} is not approved for output")
        from periphery import GPIO
        with GPIO(cfg.get("chip", chip), int(line), "out") as pin:
            pin.write(bool(value))

    def i2c_write(self, bus, address, data):
        cfg = self._require("i2c", str(bus))
        from periphery import I2C, I2CMessage
        with I2C(cfg.get("path", f"/dev/i2c-{bus}")) as device:
            device.transfer(int(address), [I2CMessage(list(bytes(data)))])

    def i2c_read(self, bus, address, register, length):
        cfg = self._require("i2c", str(bus))
        from periphery import I2C, I2CMessage
        read = I2CMessage([0] * int(length), read=True)
        with I2C(cfg.get("path", f"/dev/i2c-{bus}")) as device:
            device.transfer(int(address), [I2CMessage([int(register)]), read])
        return bytes(read.data)

    def spi_transfer(self, device, data, *, mode=0, speed_hz=500_000):
        cfg = self._require("spi", str(device))
        from periphery import SPI
        with SPI(cfg.get("path", str(device)), int(mode), int(speed_hz)) as spi:
            return bytes(spi.transfer(list(bytes(data))))

    def serial_write(self, device, baud, data):
        cfg = self._require("uart", str(device))
        from periphery import Serial
        with Serial(cfg.get("path", device), int(baud)) as serial:
            serial.write(bytes(data))
