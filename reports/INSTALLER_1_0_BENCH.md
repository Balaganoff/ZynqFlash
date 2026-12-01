# ZynqFlash Installer 1.0 bench results

| Board | Observed boot and NAND | Physical result |
|---|---|---|
| 00 | V1.3, 512 MiB, AD9226 | Earlier NAND SDR acceptance confirmed audio, FT8, waterfall and attenuator. |
| 01 | V1.2, 1 GiB, no ADC | SDR installed and verified. Cold NAND boot without SD reached UART root. WebSDR and admin returned HTTP 200. |
| 1A | V1.3, stock 2018 U-Boot, 512 MiB SD profile, 496 MiB exposed by NAND U-Boot | Minimal Linux installed and verified. Cold NAND boot without SD reached UART root and DHCP. |
| 2B | Same boot fingerprint, fixed offsets and NAND geometry as 1A | Minimal Linux installed and verified. Cold NAND boot without SD reached UART root and DHCP. |

1A and 2B report Micron MT29F2G08ABAEAWP (2c:da), 256 MiB SLC, 128 KiB eraseblocks, 2 KiB pages, 64 byte OOB and 4-bit ECC per 512 bytes. The stock boot chain was preserved. Cold NAND boot read the kernel at `0x1100000` and DTB at `0x1020000`. The two boards shared a checked boot-chain fingerprint. DDR chip markings were not inspected.

On 01 the first write reached both boot-slot readbacks. BusyBox `cp -a -n source/. destination/` skipped an existing directory and left the SDR configuration unpopulated. The automatic rollback passed readback. A repeat with per-entry copying completed and booted.

## Boot and SSH

1. Decompress the universal `.img.gz` and write the resulting disk image to the installer SD. Verify its SHA-256 against the supplied checksum for the compressed file before decompressing.
2. With the board powered off, insert SD, set the jumper to SD and start the board. Use the installer web page or UART at 115200 8N1.
3. Before erasing NAND, check the selected firmware and save any needed backups. After NAND verification succeeds, power off, remove SD, set the jumper to NAND and power on.
4. For SSH, enter the UART service shell and run `passwd` to set the individual root password or `zynqflash-ssh-key` to register a public key. Connect with `ssh root@IP` from the local IPv4 subnet of `eth0`. On the SD installer credentials last for the current RAM session. A clean NAND installation starts with a locked password.

On 2B the SD installer built at `c88dfd5` accepted both a password set with `passwd` and a public key. After a clean Minimal Linux installation and cold NAND boot without SD, both login methods passed again. In both environments a connection outside the `eth0` subnet received no SSH banner. The temporary credentials were removed after each test.

On 2B, Linux + Developer was installed from the `c88dfd5` SD card with the `a0379be` NAND engine and installer loaded into RAM. The installer accepted the stock boot chain. Boot component and system volume readback passed, and the installer returned to its UART menu. The NAND health check reported five corrected bits and zero uncorrectable errors.

2B then booted Developer from NAND (`BOOT_MODE=0x4`, `/` on `ubi0:rootfs`, no `mmcblk` devices) and reached interactive UART root. GDB server 16.3, strace 7.1, tcpdump 4.99.6, GNU Make 4.4.1 and gpioinfo 1.6.5 executed. BusyBox provides `i2cdetect`. All reported MTD ECC failure counters were zero. The first SSH handshake timed out shortly after network startup. On retry at `192.168.2.35`, root login passed with both a password set through UART and a public key. An out-of-subnet connection received no SSH banner. Temporary credentials were removed.

On 01 the same SD build passed password and key login before a clean SDR installation. After cold NAND boot without SD, WebSDR and its admin page returned HTTP 200 without an ADC. The first SSH attempt timed out during startup; a retry verified password and key login. The user also confirmed the receiver page loaded.

On 2B, the SD card updated with both FITs from the `a0379be` universal image booted directly to the installer and selected `antminer-s9-xc7010-v1.3` automatically. Both FITs were checked by SHA-256 after writing. After DHCP, the web API reported `ready` and listed both retained backups at `192.168.2.25`.
