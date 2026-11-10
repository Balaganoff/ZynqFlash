# Stage 15: original factory environment investigation

2026-11-10. Work in progress; not a stock-installer acceptance report.

The original V1.3 backup was SHA256 checked before offline examination:
`a98af619a0d4d623fa42a10c47a43877d83e97b62477477775ac307fd2b64d25`.
It is an ECC-aware main+OOB capture, not a qualified raw write-back image.
Deinterleaved analysis and extracted factory user data remain local and ignored.

The original rootfs is a valid UBI image, dynamic `rootfs` volume, PEB 131072,
LEB 126976, min I/O 2048, 1108 reserved LEBs. Its operating system identifies
as Angstrom v2013.12. It contains bmminer, its init service, mining configuration,
SysV init and Dropbear. This is the original mining NAND environment, not
Ubuntu/eRadioSDR or our Buildroot. Passwords, hashes, private keys and mining
configuration contents are deliberately excluded from this report.

The original legacy uImage identifies Linux 3.14.0-xilinx-g16220c3. Its embedded
kernel config was extracted successfully: PL353 NAND built in; Magic SysRq
**disabled**. Therefore serial SysRq cannot be advertised as a stock reboot path.

Original DTB partitions: boot [0,32 MiB), angstram-rootfs [32,176 MiB),
upgrade-rootfs [176,256 MiB). The latter includes original BBT tail and must
not be blindly adopted as a writable installation partition. Original DTB
memory declares 1 GiB; U-Boot detects physical 512 MiB and limits usable memory
to 496 MiB. DTB memory alone is insufficient to infer PCB revision.

Live UART audit of the still-original boot chain confirms FSBL 2015.4,
NAND boot mode, U-Boot 2014.01-gfb1d3e7-dirty dated 2018-03-09, original prompt
`zynq-uboot>`, usable DRAM 0x1f000000, PS IDCODE 0x13722093, NAND page 2048,
OOB 64, erase 131072. `help loady` and `help bootm` establish YMODEM and FIT
command availability. This audit rebooted our current NAND Buildroot into the
original U-Boot; it does **not** prove original factory OS installation yet.

A YMODEM probe was successfully transferred at 115200 and read back from RAM.
The 921600 attempt timed out; default remains the proven 115200. Complete RAM
FIT transfer/boot qualification is in progress. NAND was not erased in these
UART transport tests.

Primary source for historical PL353 behavior:
[Xilinx linux-xlnx xilinx-v2014.4 PL353 driver](https://github.com/Xilinx/linux-xlnx/blob/xilinx-v2014.4/drivers/mtd/nand/pl353_nand.c).
It autodetects Micron on-die ECC, bypasses controller ECC, and uses factory BBT
OOB offsets 4/20. This supports investigation, but is not proof that the exact
vendor kernel binary has no modifications. Main-area writes require measured
ECC compatibility; raw OOB replay is not authorized by the dump format itself.

0.4.0 release acceptance remains **pending**. V1.2 has not been written.
