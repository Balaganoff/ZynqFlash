# Linux/SDR recovery

ZynqFlash recovery is for restoring checked Linux/SDR snapshots and booting a
RAM recovery environment. The interactive menu does not offer a return to
factory mining software. Stock NAND remains a supported starting point for
installing Linux or SDR through the qualified UART/U-Boot bootstrap.

## Restore a Linux/SDR snapshot over SSH

```sh
python3 zynqflash.py recover --method ssh --target IP --profile PROFILE \
  --known-hosts FILE --backup backups/linux-or-sdr
python3 zynqflash.py recover --method ssh --target IP --profile PROFILE \
  --known-hosts FILE --backup backups/linux-or-sdr --apply --reboot
```

Use a checked ZynqFlash Linux/SDR snapshot for this workflow. The command
validates its manifest and board profile, runs from detached RAM, restores the
rootfs and profile boot slots, and verifies readback. The boot chain and BBT
remain preserved. Automatic recovery requires the supported zero-bad-block
map; bad-block relocation is not certified. A recovery journal is retained
locally.

## Emergency RAM boot

At a stopped, qualified U-Boot prompt, UART can load a recovery FIT from SD
or TFTP and boot it into RAM. The YMODEM path can also send ZynqFlash's
recovery FIT directly over the console. These paths provide a RAM environment
for diagnostics and Linux/SDR recovery. Merely booting RAM does not write NAND.

To stage SD recovery files:

```sh
python3 zynqflash.py recover --method sd --profile PROFILE \
  --ram-fit recovery.itb --boot-image qualified-sd-BOOT.BIN \
  --output build/sd-recovery
```

Use only a board-qualified SD BOOT.BIN. Bootloader/FSBL recovery after loss of
the first-stage boot chain requires a separately proven SD/JTAG procedure; do
not infer that capability from UART access.

## NAND archives and factory dump analysis

`zynqflash backup` saves checksummed NAND snapshots and can include an
explicitly selected SD device. ECC-aware main+OOB captures and no-ECC requests
have different semantics; neither is a generic raw write-back image. Keep
backups, extracted data, keys and recovery state local and private.

Factory NAND dumps and the retained low-level analysis tools are for hardware
compatibility research. They are not presented as a user-facing factory
firmware restore workflow.
