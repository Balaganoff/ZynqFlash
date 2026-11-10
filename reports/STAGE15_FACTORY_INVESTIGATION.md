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

## Independent RAM recovery physically verified

Original U-Boot lacks SHA256 FIT support despite supporting FIT itself.
`iminfo` rejected the SHA256-only recovery FIT, and ZynqFlash refused to boot it.
After host verification of all SHA256 image hashes, a compatible SHA1 FIT was
prepared. Kernel/DTB/ramdisk payloads were unchanged; full RAM CRC matched.
Original U-Boot verified all three SHA1 image hashes and booted Linux 5.15.36
with `root=/dev/ram0 rdinit=/init`, without SD. UART trace:
`logs/stage15-original-uboot-ram-sha1-boot.bin` (local evidence).

Fresh RAM SSH access was provisioned through UART, with a fresh per-install
host CSPRNG seed and a UART-pinned Dropbear public host key. Inspection confirmed
root type `rootfs`, `ZYNQFLASH_RAM_READY`, no attached UBI, no mmc device,
512 MiB physical RAM and NAND ECC strength4/step512; all ECC failures/corrections
zero. This demonstrates an independent recovery path through the factory boot
chain, with no historical eRadioSDR SD or preinstalled Buildroot requirement.

A new complete 256 MiB main-area coverage snapshot, with interleaved OOB,
checksums and physical bad-block maps, was acquired from detached RAM root at
`backups/stage15/pre-factory-restore` (local only). Preparing factory restoration
uses decoded main-area writes through the existing 0.3 recovery engine, never
raw OOB replay. Factory-source recovery files are derived locally and explicitly
mark inventory as the recovery layout rather than original partition labels.

Development CI run [42767006318](https://github.com/Balaganoff/ZynqFlash/actions/runs/42767006318)
passed on Python 3.10/3.12. This does not establish factory-to-NAND acceptance.

## Genuine factory NAND reproduced and booted

The original factory root, kernel and DTB were restored through the existing
0.3 recovery engine. Root and slot readback verification passed. Before restore,
current first 4 MiB boot/environment and entire 2 MiB BBT tail matched the
original capture including OOB. Neither region was rewritten.

`logs/stage15-factory-nand-boot.bin` records actual NAND boot of Linux
3.14.0-xilinx-g16220c3, original U-Boot 2014, original UBIFS root, Angstrom
v2013.12 and factory console login. UART commands confirmed the running kernel,
Angstrom OS identity, `ubi0:rootfs` mounted as UBIFS, and original bmminer binary.
This is actual restored factory mining NAND execution, not our Buildroot.
The first complete CLI factory-to-Linux installation is now in progress;
its source-environment record identifies the factory kernel/OS/miner before
reboot. Acceptance is pending successful final NAND boot and verification.

V1.2 original local capture was also examined offline. Its BootGen contains
U-Boot 2022.01, unlike the qualified V1.3 factory U-Boot 2014. Its historical
kernel window has an invalid payload CRC in the available raw forensic read.
This does not establish an original factory V1.2 bootstrap. The 0.3 V1.2 profile
supports the previously prepared hybrid boot chain; it must not be represented
as qualified factory V1.2 support. The physical .53 reference stays read-only.
