"""Build-time component selection; never installs packages into a NAND image."""
from pathlib import Path
import re

COMPONENTS = {
    'ssh': ('BR2_PACKAGE_DROPBEAR',),
    'ethernet': ('BR2_PACKAGE_IFUPDOWN_SCRIPTS',),
    'python': ('BR2_PACKAGE_PYTHON3',),
    'mqtt': ('BR2_PACKAGE_MOSQUITTO',),
    'i2c': ('BR2_PACKAGE_I2C_TOOLS',),
    'spi': ('BR2_PACKAGE_SPI_TOOLS',),
    'gpio': ('BR2_PACKAGE_LIBGPIOD', 'BR2_PACKAGE_LIBGPIOD_TOOLS'),
    'usb': ('BR2_PACKAGE_USBUTILS',),
    'uart': ('BR2_PACKAGE_PICOCOM',),
    'diagnostics': ('BR2_PACKAGE_STRACE', 'BR2_PACKAGE_ETHTOOL'),
    'nand': ('BR2_PACKAGE_MTD',),
    'busybox': ('BR2_PACKAGE_BUSYBOX',),
}

def select(source, destination, components):
    """Enable requested symbols in a saved config for Buildroot olddefconfig."""
    selected = sorted(set(x.strip() for x in components.split(',') if x.strip()))
    unknown = set(selected) - COMPONENTS.keys()
    if unknown:
        raise ValueError('unknown components: ' + ', '.join(sorted(unknown)))
    symbols = {symbol for component in selected for symbol in COMPONENTS[component]}
    lines = Path(source).read_text().splitlines()
    pattern = re.compile(r'^(?:# )?(BR2_[A-Z0-9_]+)(?:=| is not set$)')
    lines = [line for line in lines if not ((m := pattern.match(line)) and m[1] in symbols)]
    lines += [symbol + '=y' for symbol in sorted(symbols)]
    output = Path(destination)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text('\n'.join(lines) + '\n')
    return output
