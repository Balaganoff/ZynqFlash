# ZynqFlash — universal Zynq-7010 Linux/SDR platform

ZynqFlash installs and recovers Linux and SDR systems on supported Zynq-7010
boards. A stock Antminer NAND is a supported installation source: the tool can
bootstrap its own RAM installer through the qualified UART/U-Boot path and
install Linux or SDR directly. Restoring mining firmware is not a user feature.

Use `python3 zynqflash.py` for the interactive menu or
`python3 zynqflash.py --help` for CLI commands. Ready Linux/SDR bundles are
provided; users do not prepare kernel/DTB/UBI/FIT files. NAND backup, checked
Linux/SDR recovery, emergency RAM recovery, and factory-dump compatibility
analysis remain available. See [Stage 16 platform guide](docs/ZYNQFLASH.md),
[recovery guide](docs/RECOVERY.md), and [Linux / WSL2 setup](docs/INSTALL_HOST.md).

V1.2 remains read-only during the current physical work. SDR test-source status,
peripheral and FPGA validation, hardware-dependent features, and all remaining
release gates are documented separately; no RF/ADC capability is implied.

New images use DHCP by default. Network settings are kept in `/data` and can be
changed with the rollback-protected `zynqflash network` commands; see the
[network guide](docs/NETWORK_CONFIGURATION.md). Diagnose the original IQ path
with `python3 zynqflash.py sdr diagnose --target <current-address>`. The safe
V1.3 driver now binds and passes the no-data ioctl checks, but no hardware IQ
frames or RF reception have been observed; see the
[Stage 17 physical report](reports/STAGE17_HARDWARE_SDR_AUDIT_20261110.md).

The following describes the existing expert interface:

Profile-driven NAND installer for Antminer S9 XC7010 Linux and SDR Receiver.
Python 3.10+ on the host; SSH and optional pyserial for hardware transport.

Two firmware variants:

- **Linux:** clean Buildroot; choose packages/services through saved Buildroot
  configurations and menuconfig. No eRadioSDR executable or service.
- **SDR Receiver:** Buildroot with original eRadioSDR UI, HTTP/WebSocket/admin,
  SDR/Diagnostic profiles, autostart, configuration persistence and LED service.
  SOFTWARE TEST SOURCE is explicit. Real ADC/IQ and RF reception are unverified.

V1.2 and V1.3 have independent geometry, layout, boot and memory profiles.
PCB revision is never guessed from a hostname: select a profile explicitly;
measured RAM, SoC, ECC and physical MTD offsets must match before erasing.
The laboratory reference at 192.168.1.53 is protected against writes.

## Install and use

```sh
python3 -m pip install '.[hardware]'
zynqflash detect
zynqflash inspect --target 192.168.1.55 --profile antminer-s9-xc7010-v1.3 --known-hosts /path/to/verified-known-hosts
zynqflash build --profile antminer-s9-xc7010-v1.3 --variant linux
zynqflash build --profile antminer-s9-xc7010-v1.3 --variant sdr
zynqflash flash --target 192.168.1.55 --package /path/to/firmware.pkg --known-hosts /path/to/verified-known-hosts
zynqflash flash --target 192.168.1.55 --package /path/to/firmware.pkg --known-hosts /path/to/verified-known-hosts --apply --reboot
zynqflash verify --target 192.168.1.55 --profile antminer-s9-xc7010-v1.3 --known-hosts /path/to/verified-known-hosts
zynqflash menu
```

Without `--apply`, flash validates and prints its plan. Applying firmware first
transitions a supported BusyBox NAND Linux into RAM, re-execs PID 1, detaches
UBI, acquires and verifies a complete exposed NAND backup, then erases/writes
bounded kernel/DTB/script and rootfs ranges. It verifies ECC-aware slot reads
and the logical UBIFS volume hash before mounting. Boot chain and BBT are
preserved. On failure it attempts checked slot/root recovery and leaves RAM
SSH running; its transaction journal records whether rollback succeeded.

**Requirements:** a supported Linux MTD/ECC driver and BusyBox init, working
strict-key SSH, and the profile's qualified existing FSBL/FPGA/U-Boot. Packages
are checked against an exact ECC-aware compatibility reference of that boot
image. This release does not replace BootROM/FSBL/U-Boot or certify recovery
from an erased boot chain. SD/UART can supply a RAM installer when NAND Linux
cannot start. Arbitrary Zynq boards require independently qualified profiles.

## Customize and build

```sh
zynqflash customize --profile antminer-s9-xc7010-v1.3 --variant linux --menuconfig --output configs/my-linux.config
zynqflash build --profile antminer-s9-xc7010-v1.3 --variant linux --config configs/my-linux.config --output build/my-linux
```

Default builds reuse the laboratory's existing Stage 13/clean Linux artifacts.
`--config` or `--from-source` invokes Buildroot with a separate output tree.
No packages are installed into a running NAND filesystem. Configure Python,
MQTT, GPIO/I2C/SPI tools and other Buildroot packages before building. Controller
support is a kernel/DT choice. Default platform configs include SSH and NAND
maintenance tools. `--authorized-key FILE.pub` can provision public access for
a new RAM installer. Otherwise normal flashing preserves the target's access
keys, network configuration and `/etc/zynqflash/user/` data.

Pinned source preparation, dependencies, firmware formats and recovery are in
[the operational guide](docs/ZYNQFLASH.md). Hardware qualification is tracked
separately from feature implementation; do not infer RF or bootloader-recovery
support from a successful package build.

## Development

```sh
python -m unittest discover -s tests -p test_zynqflash.py -v
python -m unittest discover -s tests -p test_stage14.py -v
```

GitHub Actions tests Python 3.10 and 3.12. NAND/SD backups, keys, captured user
configuration, firmware binaries and build trees are local-only and excluded
from source publication.
