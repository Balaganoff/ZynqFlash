# Stage 13 V1.3 NAND installation — 2026-11-09

Target: experimental Antminer S9 V1.3, 512 MiB, 192.168.1.55.
Reference V1.2 was not accessed or modified. Credentials are not included.

## Access and recovery

SSH password and UART root login succeeded. Added the existing workstation public
key to the original SD Linux authorized_keys for subsequent authenticated work.
UART was identified by FT232R serial A5069RR4 and used at 115200 8N1.
SD boot files (including nested files) and the first 4 MiB were saved under
backups/antminer-s9-v1.3/sd-20261109 with hashes. This is a boot-area backup,
not a complete 32 GB SD image. Original SD boot configuration is retained.
Installation/recovery files are on SD ext4 at /root/stage13. An initial partial
copy on the full FAT partition was removed; FAT boot files were not replaced.

A reboot captured in logs/stage13-20261109-jumper-reboot.bin showed U-Boot
2022.01, modeboot=sdboot and BOOT_MODE register 0xf800025c = 0x5. This warm
restart does not establish the effective jumper position after power cycling.

## NAND prerequisites

Original 276824064-byte ECC-aware main+OOB backup passed its SHA256 manifest.
A fresh complete read, concatenating installer MTDs in physical order 3,2,1,0,
compared exactly with the original capture (cmp exit 0). This was an ECC-aware
read, not a raw write-back image. No uncorrectable ECC failures occurred.
Physical bad-block ioctl scans reported zero bad blocks in all 2048 PEBs.
The saved BBT-signature pages in blocks 2046/2047 have an all-FF 512-byte
2-bit bitmap, consistent with no recorded bad blocks. No BBT repair was run.

Measured geometry: Micron MT29F2G08ABAEAWP, 256 MiB, page 2048+64 OOB,
eraseblock 131072 bytes, on-die ECC, 4 bits per 512-byte step.

## Installed data

The existing Stage 13 partitioned writable Linux 5.15.36 kernel was reused.
Its driver disables automatic BBT scanning/writing. The installer FIT booted
from SD into RAM, registered four DT partitions, and enabled writes only to
boot-area and rootfs. Installer partition order was reversed; the production
DT order was corrected explicitly before installation.

Production layout:

| MTD | Name | Physical range | Policy |
| --- | --- | --- | --- |
| 0 | boot-area | 0x00000000..0x02000000 | writable; only slots below changed |
| 1 | rootfs-ubi | 0x02000000..0x0b000000 | installed UBIFS |
| 2 | upgrade-reserved | 0x0b000000..0x0fe00000 | read-only |
| 3 | bbt-tail | 0x0fe00000..0x10000000 | read-only |

Legacy NAND U-Boot offsets were retained: uImage at 0x01100000 (4787872 bytes,
37 erased PEBs), DTB at 0x01020000 (one erased PEB). ECC-aware readback of both
matched the input files. FSBL, FPGA partition, U-Boot and environment ranges
were not rewritten. The first 0x01020000 main bytes plus associated OOB and
all 16 tail PEBs were re-read after installation and compared exactly with the
original backup. Captures are named *postinstall-20261109.bin in the NAND
backup directory.

Final rootfs was built with root ownership (-U), max 1152 LEBs, initial volume
130 MiB and autoresize. It mounted successfully at 1108 LEBs with all 40 bad-PEB
reserve blocks available; bad and corrupted PEBs were zero. The earlier trial
rootfs was replaced to correct ownership and avoid its reserve warning.
Static IP is 192.168.1.55/24. Recovery MTD tools are included. The UART-verified
Dropbear key was persisted in a real /etc/dropbear directory. Fingerprint:
SHA256:L2o6COaM3tNph7ctb2oSQn1Ax3PpmqkNm805C1LjqLE.

Preparation scripts: tools/prepare_stage13_nand_install.py and
 tools/prepare_stage13_nand_rootfs_install.sh. The install script
 tools/stage13_install_nand_v13.sh guards the observed reverse installer MTD
 order. Its first run completed kernel/DTB readback and rootfs mounting but
 stopped at the Dropbear symlink; the final rootfs installation and persistence
 steps were subsequently completed separately. Do not interpret the missing
 final marker in the first log as a kernel or DTB write failure.
Final artifact hashes: build/stage13/nand-install/INSTALL-SHA256SUMS.

## Physical runtime validation

After reboot, the SD U-Boot loaded the installed kernel/DTB inputs from SD
ext4, without an initramfs. Linux attached production mtd1 and mounted
ubi0:rootfs as /. No SD filesystem was mounted in this runtime.
/proc/cmdline: console=ttyPS0,115200 clk_ignore_unused earlycon ubi.mtd=1
root=ubi0:rootfs rootfstype=ubifs rw rootwait.
Strict SSH authentication succeeded with the persisted key. websdr.bin and its
supervisor ran; main / and /admin returned HTTP 200 on port 8073. All MTD ECC
failure counters were zero at runtime inspection.

The application still uses WEBSDR_TEST_SOURCE=1, inherited from the Stage 13
Buildroot artifacts. ADC/RF reception and FPGA compatibility are not validated.
This is a NAND-root Buildroot/eRadioSDR runtime, not yet a proven autonomous
BootROM-to-NAND boot. The NAND FSBL/U-Boot path and ECC compatibility with the
newly written slots require a cold boot with SD removed.

Logs: stage13-20261109-installer-boot.bin, nand-install.txt,
rootfs-final-install.txt, nand-root-boot.bin, nand-runtime.txt under logs/.
Clean poweroff completed: UART logged UBIFS background-thread shutdown and
reboot: System halted. The board awaits physical power cycling with SD removed.
A UART capture was started in logs/stage13-20261109-cold-nand-boot.bin.


## Cold boot without SD — verified

The owner removed SD and cycled V1.3 power while UART capture was active.
logs/stage13-20261109-cold-nand-boot.bin records the complete startup:

- Original FSBL 2015.4 (March 2018): Boot mode is NAND, NAND initialized,
  FPGA partition loaded, SUCCESSFUL_HANDOFF to 0x04000000.
- Original U-Boot 2014.01 (March 2018): NAND 256 MiB; default environment
  selected after its pre-existing bad CRC warning. It read 8 MiB at NAND
  0x01100000 and 128 KiB at 0x01020000, verified the new legacy kernel image,
  and started Linux. No boot command was entered by the operator.
- Linux mounted ubi0:rootfs as / and completed Buildroot startup. U-Boot's
  bootargs set mem=496M; Linux MemTotal was 492200 kB, consistent with that
  cap on the physical 512 MiB board. That cap is retained, not changed here.
- BOOT_MODE 0xf800025c was 0x00000004 over both strict SSH and UART.
  /sys/class/block contained no mmcblk device and no SD mount existed.
- SSH key authentication and UART root shell both worked after cold boot.
  The persisted host-key fingerprint matched. eRadioSDR and its supervisor
  started automatically; / and /admin returned HTTP 200 on port 8073.
- UBI reported 1152 good PEBs, zero bad/corrupted PEBs, 40 reserved bad-PEB
  handling blocks, rootfs 1108 LEBs. All four MTD ecc_failures were zero.

This supersedes the earlier pending-cold-boot status above. Autonomous
BootROM -> NAND FSBL/FPGA/U-Boot -> NAND kernel/DTB -> NAND UBIFS Buildroot
is physically verified with SD absent. The board is left running this system
at 192.168.1.55. The original SD remains a recovery path.

Application scope remains unchanged: WEBSDR_TEST_SOURCE=1 was confirmed in
the cold-booted process environment. RF/ADC reception and compatibility with
the FPGA programmed by the NAND FSBL are not claimed.
Runtime evidence: logs/stage13-20261109-cold-nand-runtime.txt and
logs/stage13-20261109-cold-nand-console.bin.
