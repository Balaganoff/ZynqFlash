# Stage 16 V1.3 NAND expansion: physical validation

Date: 2026-11-10. Target: experimental XC7010 V1.3, 512 MiB RAM, 256 MiB NAND.

## Migration and preservation

Before the destructive migration, the live MTD2 `upgrade-reserved` partition was
confirmed not to participate in the running root mount or U-Boot kernel/DTB
load path. Three existing full-chip backups were checked; each covered 256 MiB
and passed manifest/hash verification. The installer then took a fresh complete
ECC-aware backup in the RAM environment before writing. The change was limited
to the root UBI area and its MTD description: FSBL, FPGA, U-Boot, environment,
and BBT were not rewritten.

The new map is boot-area 0–32 MiB, root UBI 32–254 MiB, protected BBT tail
254–256 MiB. The prior 78 MiB miner UBI/UBIFS was inside the replaced area.
There is no `upgrade-reserved` partition in the live MTD table. Comparing the
pre-migration and post-migration full-chip backups at the former reserve offset
showed all 624 of its 128 KiB eraseblocks changed. The backups remain local and
are not part of this report or the repository.

The migration snapshotted `/data` before reboot, recreated the expanded UBI,
restored the user files, and checked their SHA256 values. All 19 files matched
the pre-migration manifest, including WebSDR configuration. The current
`--data-size auto` plan allocates 1,135 LEBs (144,117,760 bytes) to `/data`;
`48M` was also physically tested at 441 LEBs (55,996,416 bytes).

## Physical sequence

1. Legacy-layout SDR was installed onto the expanded layout using the UART
   RAM-installer path. Pre-write backup, UBI readback, slot readback, data
   migration, and NAND boot verification succeeded.
2. SDR `auto` → Linux `auto` was installed and verified. All 19 `/data` file
   hashes remained unchanged.
3. Linux `auto` → SDR `48M` was installed. All 19 files were migrated and
   verified; the smaller data volume was mounted after boot.
4. SDR `48M` → SDR `auto` was installed. Data migration was hash-verified and
   the final system booted SDR from NAND.
5. Final live verification confirmed current MTD labels and boundaries,
   `/sys/class/ubi/ubi0/mtd_num=1`, root UBIFS, `/data` mounted from `ubi0:data`,
   no MMC block device, HTTP `/` and `/admin` status 200, and the three tested
   WebSocket endpoints upgraded with status 101.

All full backup manifests used for these operations report zero uncorrectable
ECC failures and zero marked bad blocks. Final live ECC counters were zero.
The booted system reports `root=ubi0:rootfs ubi.mtd=1`; NAND boot without an SD
was observed after the installer reboot. The current variant is SDR.

## Limits

A true cold power removal/on cycle was not performed in this validation window;
only reboot-based NAND boot was confirmed. Do not describe cold-boot validation
as complete. V1.2 was not modified. The report does not claim validation of
real ADC/RF reception, HDMI, or transmit functions.
