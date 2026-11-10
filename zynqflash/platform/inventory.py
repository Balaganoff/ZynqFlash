"""Read-only Linux peripheral inventory; never scans or drives external pins."""
from pathlib import Path


def inventory(root="/"):
    root = Path(root)
    devices = []
    patterns = {
        "gpio": "dev/gpiochip*",
        "i2c": "dev/i2c-*",
        "spi": "dev/spidev*",
        "uart": "dev/ttyPS*",
        "fpga-manager": "sys/class/fpga_manager/fpga_manager*",
        "pwm": "sys/class/pwm/pwmchip*",
    }
    for kind, pattern in patterns.items():
        paths = sorted(root.glob(pattern))
        devices.append({"interface": kind, "nodes": ["/" + str(p.relative_to(root)) for p in paths], "detected": bool(paths)})
    return {"mode": "read-only inventory", "interfaces": devices, "does_not_probe_i2c_addresses": True}
