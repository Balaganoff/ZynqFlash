# Stage 16 persistent storage: V1.3 physical validation

Date: 2026-11-10
Target: experimental Antminer S9 XC7010 V1.3, NAND boot, no SD attached.

## Layout and pre-write evidence

The measured NAND is 256 MiB with a 128 KiB eraseblock, 2 KiB page, 64-byte OOB, ECC strength 4, and 512-byte ECC step. MTD boundaries were not changed: boot-area 0–32 MiB, rootfs UBI 32–176 MiB, upgrade-reserved 176–254 MiB, and BBT tail 254–256 MiB. `/data` is a second UBIFS volume in the existing MTD1 UBI device.

Before each destructive UBI relayout the installer captured a full ECC-aware main+OOB backup and scanned bad-block markers. The pre/post resize manifests both report zero bad blocks on all four MTDs and zero uncorrectable ECC failures. MTD2 is populated with an older UBI/UBIFS filesystem, so the upgrade-reserved MTD was left untouched. The MTD2 ECC-aware OOB image hash is identical before/after resize (`44d1e00930fceb3b4e5b31dd6cee91e427a6f65c38324a553c7c358e7b0699f7`); the MTD3 BBT-tail image hash is also identical (`e208027f64fa2b80dadabea646f2398f53d3cd6cf9a8004ef7933d90a41020ac`). No FSBL, U-Boot, FPGA, or BBT write was part of the operation.

## Test sequence and results

The installed sequence was SDR `auto` → SDR `48M` → Linux `auto`; before that, Linux `auto` → SDR `auto` was also exercised. All packages reused existing validated Buildroot/kernel/DTB artifacts. Each installer result reported verified NAND readback and autonomous boot (`boot_verified: true`). A cold reboot was also completed with no SD device present.

- SDR `auto`: data volume 542 LEB / 68,820,992 bytes. Linux ↔ SDR update with the same volume geometry used a rootfs-only update and did not rewrite `/data`.
- SDR `48M`: data volume 441 LEB / 55,996,416 bytes. Resize recreated the UBI volume table, copied the data to the RAM installer, restored it, and verified each of the 19 files by SHA256 before reboot.
- Linux `auto`: returned to the 542 LEB data volume. `/proc/mounts` showed `ubi0:data /data ubifs`; `df` reported 58.8 MiB total, 120 KiB used, and 58.7 MiB available. `/` was UBIFS and no MMC device existed.
- Three explicit persistence files retained these hashes across reboot, both variant changes, and resize:
  - `9e4deead582577986bf9a60e7730f8e8bfe3a7a8a7eba2da1534ba8f7a33ffa9`
  - `9369c61d03d230df4d804598b1284bc7377bb43e43928ca1044253db5e96cc2b`
  - `4537025516318c1c7ead7e6e82ed6a37613a785c0edf2a0351ca806e312c21e2`
- Existing WebSDR settings migrated from the prior rootfs into `/data/websdr`; 16 files and aggregate relative-path/content hash `f70fcec959ec83b27e516d93a3e5a0ce79ba0f93f3f28d6dd196360d5562e2ef` persisted across updates. On the SDR boot, HTTP `/` and `/admin` returned 200 and three WebSocket endpoints passed HTTP 101 upgrade/accept verification. The final Linux image correctly did not contain the SDR executable.
- Final live MTD inventory reported `ecc_failures=0` for MTD0–MTD3. NAND bad-block scans found zero marked bad blocks. BBT and the reserved MTD2 contents remained unchanged.

## Scope limits

This proves `/data` mount, file-level integrity, migration, same-size preservation, resize from 48M to auto, Linux/SDR transitions, and boot from NAND on this V1.3 board. V1.2 has a distinct profile and remains read-only; its geometry-derived plan has not been physically exercised. External GPIO/I²C/SPI accessories, HDMI, real ADC/RX, and RF transmit are not validated by this storage test.
