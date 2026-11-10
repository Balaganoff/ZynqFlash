# Stage 15 archive: stock-board Linux/SDR installer

Stage 15 added the one-command installer now maintained as part of Stage 16.
An ordinary stock NAND system is a supported starting point for installing
ZynqFlash Linux or SDR. The user-facing workflow does not restore mining
firmware. Historical eRadioSDR/PYNQ/Altminer SD cards are not prerequisites.

## Current installer entry points

```sh
python3 zynqflash.py
python3 zynqflash.py install --help
python3 zynqflash.py install --target BOARD_IP --variant sdr --apply
```

On boards without a usable SSH session, the qualified UART/U-Boot path selects
a profile from measured hardware, saves the NAND snapshot locally, starts
ZynqFlash's RAM installer and writes the requested Linux or SDR package:

```sh
python3 zynqflash.py install --target BOARD_IP --variant sdr \
  --bootstrap uart --port /dev/serial/by-id/YOUR_ADAPTER --apply
```

This bootstrap does not require an existing third-party SD card. The package
and board compatibility are checked before NAND writes. NAND backups,
transaction state and recovery material remain local and must not be published.
The normal Linux/SDR recovery workflows are described in
[RECOVERY.md](RECOVERY.md).

## Historical validation

Stage 15 installation from a stock-board state to Linux and SDR was physically
validated on V1.3. This is evidence for stock-board installation compatibility,
not a user procedure for restoring the original system. Detailed engineering
evidence and factory dump analysis are retained in
[STAGE15_FACTORY_INVESTIGATION.md](../reports/STAGE15_FACTORY_INVESTIGATION.md).
The underlying backups and low-level analysis tools remain preserved locally.

Stage 16 is the active development branch. V1.2 remains read-only during the
current physical work. Real RF/ADC reception and WSL2 hardware flashing are not
claimed as physically verified.
