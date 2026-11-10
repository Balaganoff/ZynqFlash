"""Small device drivers with an injectable bus backend."""
from __future__ import annotations


class I2CRegisterDevice:
    def __init__(self, backend, bus, address):
        if not 0x03 <= int(address) <= 0x77:
            raise ValueError("I2C address must be a 7-bit non-reserved address")
        self.backend, self.bus, self.address = backend, int(bus), int(address)

    def read(self, register, length=1):
        if not 0 <= register <= 255 or not 1 <= length <= 256:
            raise ValueError("invalid I2C register read")
        return self.backend.i2c_read(self.bus, self.address, register, length)

    def write(self, register, values):
        values = bytes(values)
        if not 0 <= register <= 255 or len(values) > 255:
            raise ValueError("invalid I2C register write")
        self.backend.i2c_write(self.bus, self.address, bytes([register]) + values)


class OLED128x64:
    """Monochrome page framebuffer for SSD1306 or SH1106; bus writes are explicit."""
    def __init__(self, backend, bus=0, address=0x3C, controller="ssd1306"):
        if controller not in {"ssd1306", "sh1106"}:
            raise ValueError("controller must be ssd1306 or sh1106")
        self.backend, self.bus, self.address, self.controller = backend, bus, address, controller
        self.width, self.height = 128, 64
        self.buffer = bytearray(self.width * self.height // 8)

    def initialize(self):
        commands = [0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
                    0x8D, 0x14, 0x20, 0x00, 0xA1, 0xC8, 0xDA, 0x12,
                    0x81, 0x7F, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF]
        self.backend.i2c_write(self.bus, self.address, bytes([0x00, *commands]))
        return {"controller": self.controller, "initialized": True, "simulated": self.backend.simulated}

    def clear(self, color=0):
        if color not in {0, 1}:
            raise ValueError("color must be 0 or 1")
        self.buffer[:] = bytes([0xFF if color else 0]) * len(self.buffer)

    def set_pixel(self, x, y, color=1):
        if not 0 <= x < self.width or not 0 <= y < self.height or color not in {0, 1}:
            raise ValueError("pixel coordinate/color out of range")
        index = x + (y // 8) * self.width
        mask = 1 << (y & 7)
        self.buffer[index] = self.buffer[index] | mask if color else self.buffer[index] & ~mask

    def flush(self):
        column_offset = 2 if self.controller == "sh1106" else 0
        for page in range(8):
            self.backend.i2c_write(self.bus, self.address, bytes([0x00, 0xB0 | page, 0x00 | (column_offset & 0x0F), 0x10 | (column_offset >> 4)]))
            start = page * self.width
            self.backend.i2c_write(self.bus, self.address, bytes([0x40]) + self.buffer[start:start + self.width])
        return {"bytes_written": len(self.buffer), "simulated": self.backend.simulated}


class BME280:
    """BME280 identity and raw sample reader; compensation is deliberately not guessed."""
    def __init__(self, backend, bus=0, address=0x76):
        self.registers = I2CRegisterDevice(backend, bus, address)

    def identify(self):
        chip_id = self.registers.read(0xD0)[0]
        if chip_id != 0x60:
            raise RuntimeError(f"unexpected BME280 chip id 0x{chip_id:02x}")
        return {"chip_id": chip_id, "device": "BME280", "simulated": self.registers.backend.simulated}

    def raw_sample(self):
        data = self.registers.read(0xF7, 8)
        pressure = (data[0] << 12) | (data[1] << 4) | (data[2] >> 4)
        temperature = (data[3] << 12) | (data[4] << 4) | (data[5] >> 4)
        humidity = (data[6] << 8) | data[7]
        return {"pressure_raw": pressure, "temperature_raw": temperature, "humidity_raw": humidity,
                "units": "raw ADC; compensation calibration not applied"}


class RotaryEncoder:
    """Deterministic quadrature transition decoder suitable for GPIO-event input."""
    _TRANSITIONS = {0b0001: 1, 0b0010: -1, 0b0100: -1, 0b0111: 1,
                    0b1000: 1, 0b1011: -1, 0b1101: -1, 0b1110: 1}
    def __init__(self):
        self.previous = 0
        self.position = 0

    def update(self, a, b):
        if a not in {0, 1} or b not in {0, 1}:
            raise ValueError("encoder inputs must be 0 or 1")
        current = (a << 1) | b
        self.position += self._TRANSITIONS.get((self.previous << 2) | current, 0)
        self.previous = current
        return self.position


class HD44780I2C:
    """HD44780 4-bit transport; backpack bit mapping must be explicitly configured."""
    def __init__(self, backend, bus, address, mapping):
        required = {"rs", "enable", "backlight", "d4", "d5", "d6", "d7"}
        if set(mapping) != required or len(set(mapping.values())) != len(required):
            raise ValueError("explicit unique PCF8574 bit mapping is required")
        if any(not 0 <= int(bit) < 8 for bit in mapping.values()):
            raise ValueError("PCF8574 bit indexes must be 0..7")
        self.backend, self.bus, self.address, self.mapping = backend, bus, address, mapping

    def _write_nibble(self, value, rs):
        mask = (1 << self.mapping["backlight"]) | (1 << self.mapping["rs"] if rs else 0)
        for idx, key in enumerate(("d4", "d5", "d6", "d7")):
            if value & (1 << idx):
                mask |= 1 << self.mapping[key]
        en = 1 << self.mapping["enable"]
        self.backend.i2c_write(self.bus, self.address, bytes([mask | en, mask]))

    def write_byte(self, value, data=False):
        if not 0 <= value <= 255:
            raise ValueError("LCD byte out of range")
        self._write_nibble(value >> 4, data)
        self._write_nibble(value & 0x0F, data)
