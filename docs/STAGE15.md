# Stage 15 development: factory-board installer

Status: development, not stable 0.4.0. The 0.3 NAND transaction engine is reused.
The acceptance case is original Bitmain mining firmware in NAND -> ZynqFlash
-> Linux/SDR in NAND. Reinstalling our Buildroot does not establish this case.
Historical eRadioSDR/PYNQ/Altminer SD cards are not prerequisites or proof.

Entry point: `python3 zynqflash.py`. Every command supports `--help`.

Current development interface:

```sh
python3 zynqflash.py install --help
python3 zynqflash.py install --target BOARD_IP \
  --profile antminer-s9-xc7010-v1.3 --variant sdr --package firmware.pkg
```

Without `--apply`, the SSH path inspects and prints a compatibility fingerprint
and NAND transaction plan. `--board-id FINGERPRINT` checks a previously recorded
compatibility ID. This ID is not a globally unique board serial. PCB revision
is explicitly selected and measured RAM/NAND/boot-chain compatibility checked.

The UART development path is:

```sh
python3 zynqflash.py install --target BOARD_IP \
  --profile antminer-s9-xc7010-v1.3 --variant sdr --package firmware.pkg \
  --bootstrap uart --port /dev/serial/by-id/YOUR_ADAPTER --apply
```

It intercepts the original U-Boot, transfers the bundled RAM recovery FIT via
YMODEM, verifies chunk/whole CRC and FIT hashes, boots into RAM, provisions
fresh SSH access over the attached UART and pins the host public key obtained
there. It never requires factory Linux SSH access or an existing third-party
SD. If the stock OS is already running and no authenticated reboot path exists,
a physical reset is necessary to intercept autoboot; the tool cannot electrically
reset a board whose UART has only TX/RX/GND connected. `--reboot-from-ssh` uses an
already authenticated SSH connection when available.

The package is verified before bootstrap. The original FSBL/FPGA/U-Boot prefix
must match the firmware compatibility reference before NAND erase. The existing
0.3 engine snapshots all exposed NAND partitions and maps bad blocks before
writing, preserves boot chain and BBT, verifies readback, and attempts snapshot
rollback on failure. Recovery FIT and transaction state are saved locally.
Do not publish the state directory: it includes original NAND data and access
keys. Complete bootloader replacement recovery is not qualified.

`install --components python,mqtt` requires a ready package actually built with
those components. It refuses a package lacking them before NAND erase.
`install --config FILE` requires an exact matching saved build configuration.
No packages are injected into a finished NAND filesystem.

To prepare a custom saved configuration:

```sh
python3 zynqflash.py customize --profile antminer-s9-xc7010-v1.3 \
  --variant linux --components python,mqtt,i2c --output my-linux.config
python3 zynqflash.py build --profile antminer-s9-xc7010-v1.3 \
  --variant linux --config my-linux.config
```

Components: ssh, ethernet, usb, uart, i2c, spi, gpio, python, mqtt, busybox,
diagnostics, nand. Buildroot resolves dependencies at build time. Kernel driver
availability is bounded by the qualified kernel; selecting a userspace utility
does not establish physical peripheral support.

Remaining before 0.4.0: completed original-U-Boot RAM recovery qualification,
factory NAND restoration and factory-to-new-NAND physical acceptance, ready-kit
delivery, integrated guided discovery/menu, stock V1.2 qualification, Linux/WSL2
hardware qualification and CI. Host setup is documented in [INSTALL_HOST.md](INSTALL_HOST.md); WSL2 hardware flashing remains untested. The protected physical V1.2 remains read-only. Real RF/ADC
reception remains unverified.
