# ZynqFlash platform and operations

ZynqFlash provides Linux and SDR systems for supported Zynq-7010 platforms.
An existing stock NAND system is a supported installation starting point:
the qualified UART/U-Boot path loads ZynqFlash's own RAM installer and writes
the selected Linux or SDR package. The user-facing product flow is not a
factory mining firmware restore.

## Components

`hardware/detect.py` acquires actual sysfs/DT/RAM measurements and verifies an
explicit board profile. `hardware/ssh.py` carries strict SSH commands and binary
streams, and enforces protected targets. `profile.py` validates geometry and
partition alignment. `builder.py` configures Buildroot and creates profile-bound
software artifacts. `firmware.py` seals/checks/extracts firmware packages.
`backup.py` acquires/checks NAND and SD. `engines/nand.py` performs RAM migration,
physical writes, readback and rollback. `recovery.py` restores checked Linux/SDR snapshots
or prepares SD/UART RAM recovery. `hardware/uart.py` retains read-only U-Boot
audits. `resources/enter-ram.sh` implements the tested BusyBox PID 1 re-exec.
Local JSONL transaction logs contain operations and outcomes, not credentials.

## Connection

Use `--target IP` (or `root@IP`), `--known-hosts FILE` and optional `--identity
FILE`. Host-key checking is always strict; there is no accept-all key option.
Provision keys through an existing trusted console/SSH session. Never commit
private keys or device host keys. `detect` with no target lists local UARTs and
available profiles. `inspect --target IP --profile ID` checks hardware without
sending mutation commands. It does not claim a detected PCB silkscreen.

## Profiles and installation boundaries

V1.3's current map is boot-area 0..32 MiB, expanded root UBI 32..254 MiB,
and protected BBT tail 254..256 MiB. ZynqFlash explicitly recognizes its old
32..176 MiB root plus 176..254 MiB `upgrade-reserved` map as a migration source;
the installer snapshots `/data`, captures a complete ECC-aware NAND backup,
and uses the UART RAM installer to transition it. Direct flash is refused while
the target reports this legacy map. Its legacy U-Boot reads DTB at 0x01020000
and uImage at 0x01100000. V1.2's independently measured map uses rootfs from 32 MiB to
0x0ff20000 and a separate tail reserve; its U-Boot loads zImage/DTB from UBIFS
using a boot script at 0x009c0000. These layouts are not interchangeable.

The fixed boot slots are checked for bad blocks rather than silently shifted.
UBI handles bad blocks and erase counters for rootfs. Linux on-die-ECC main
writes are used; the program never synthesizes or replays OOB ECC bytes.
Current boot image compatibility is checked before entering RAM or erasing.
FSBL/FPGA/U-Boot replacement remains unqualified and is not attempted. The V1.2 verified bootstrap page is matched and preserved rather than
rewritten through the original read-only MTD. Other
existing read-only MTD partitions are refused for writes; use the matching RAM
installer/kernel rather than forcing unknown MTD semantics.

## Firmware format

A `.pkg` is a bounded gzip tar of regular basename-only files. No symlinks,
traversal, duplicate names or oversized extraction are accepted. A v3 manifest
binds variant, profile, RAM, NAND geometry, ECC, layout, software revisions,
boot compatibility, build provenance and artifact sizes/SHA256. All artifact
hashes and SHA256SUMS are checked against the trusted local profile.

Artifacts include zImage, profile DTB, uImage or boot script, rootfs.ubifs,
rootfs.ubi, reference boot-image.bin, buildroot.config and recovery initramfs/FIT.
The reference boot image is for compatibility checking and preservation; its
presence is not permission or qualification to replay it through raw NAND.
Checksums detect corruption; packages are not cryptographically signed releases.

For an installed console script, run builds in the source checkout or set
`ZYNQFLASH_WORKSPACE=/path/to/websdr-buildroot`. Runtime read-only commands
do not require a Buildroot checkout.

## Reproduce software inputs

Host dependencies: Git, make, GCC build prerequisites for Buildroot, bc, rsync,
Python 3.10+, device-tree-compiler, U-Boot mkimage/dumpimage, and normal Buildroot
host dependencies documented in the pinned upstream tree.

```sh
scripts/prepare-stage14-sources.sh
scripts/build-stage14-kernel.sh
zynqflash build --profile antminer-s9-xc7010-v1.3 --variant linux --from-source
```

The scripts pin Buildroot commit d5180309b1b66ef3b8eaccca70ad69be8e0729a1,
Linux commit 19984dd147fa7fbb7cb14b17400263ad0925c189 and the SHA256-checked Bootlin
2026.08-1 toolchain. eRadioSDR source is pinned in its Buildroot package. Kernel
configuration, no-BBT-write patch and revision-specific DTS are in
`buildroot/external/board/zynqflash/`. Buildroot defconfigs select the variant
and services. User saved configs are inputs to olddefconfig and the complete
Buildroot build, not runtime package-manager operations.

Qualified BootGen images must be supplied from the owner's local artifacts at
the profile's `builder.boot_image_cache` path. They are not downloaded, invented,
or committed. Existing kernel/DTB caches are reused unless the kernel script is
explicitly run. Cached builds record their exact original .config and hashes;
`--config` creates a fresh output rather than relabeling a reused tree. Software
sources/configuration are pinned, but UBIFS generates a fresh filesystem UUID;
byte-identical package regeneration is not claimed.

## Backup

```sh
zynqflash backup --target 192.168.1.55 --profile antminer-s9-xc7010-v1.3 --known-hosts FILE --output backups/my-board
zynqflash backup --target IP --profile ID --known-hosts FILE --sd /dev/mmcblk0 --output backups/with-sd
```

Normal acquisition is ECC-aware main+OOB, preserving bad-block positions.
`--raw` requests nanddump no-ECC reads, clearly labeled as an unqualified
chip-level bypass; it does not turn an ECC-aware read into a raw recovery image.
The manifest records format semantics, physical bad-block ioctl map, geometry,
coverage and checksums. Bootloader, environment and kernel are covered by their
physical boot-area ranges; rootfs is a separate partition capture. SD is an
explicit whole block device, never a guessed host /dev/sdX.

A backup while UBIFS is mounted is marked non-atomic. Flash automatically backs
up after detaching UBI. A complete V1.3 backup covers all 256 MiB plus OOB.
V1.2's historical MTD map omits its tail reserve: the manifest reports that
coverage gap instead of claiming a full chip capture. Expose a separately
qualified read-only whole-chip/tail MTD for complete V1.2 archival acquisition.
The reference target remains read-only; no helper is uploaded there.

## Linux/SDR and emergency recovery

The recovery menu restores a checked ZynqFlash Linux/SDR snapshot or starts a
RAM recovery environment over UART/SD. It does not offer a factory mining
system restore. NAND acquisition remains available for disaster analysis and
compatibility research; keep those dumps private and retain their manifests.

SSH restore of a checked Linux/SDR snapshot's rootfs and profile boot slots:

```sh
zynqflash recover --method ssh --target IP --profile ID --known-hosts FILE --backup backups/my-board
zynqflash recover --method ssh --target IP --profile ID --known-hosts FILE --backup backups/my-board --apply --reboot
```

It verifies profile/layout and runs in detached RAM. Main bytes are decoded from
the backup, written through Linux ECC and read back. Automatic recovery currently
requires an unchanged zero-bad-block map; relocation recovery is not certified.
Failure leaves RAM access and a journal for investigation. Boot chain and BBT
are never restored wholesale by this command.

Prepare an SD recovery directory using a separately qualified **SD** BOOT.BIN:

```sh
zynqflash recover --method sd --profile ID --ram-fit recovery.itb --boot-image /path/to/qualified-sd-BOOT.BIN --output build/sd-recovery
```

Copy the staged files onto the explicitly identified SD FAT partition, select
SD boot physically and reset. This prepares files, not a whole-device SD writer.
An SD recovery directory contains ZynqFlash's RAM recovery FIT and a separately
qualified SD BOOT.BIN. The generated FIT/SD combination must be tested before
claiming an end-to-end recovery fixture.

At an already stopped U-Boot prompt, `recover --method uart --profile ID --port
/dev/serial/by-id/... --ram-fit recovery.itb --apply` loads from SD and boots
only after iminfo success. Add `--serverip IP` to use an externally running TFTP
server instead of SD. The target must already have a suitable U-Boot ipaddr.
No NAND write is sent by UART RAM recovery. If FSBL/U-Boot is gone, full recovery
requires a separately proven SD/JTAG route; this release makes no such claim.

## Logs and limitations

`zynqflash logs --directory logs` lists transaction journals. Each write logs
preflight, backup, erase/write, slot readback, UBIFS readback and result. The
CLI returns nonzero on failed checks. A failure never prints a successful flash.
V1.2 installer support is implemented but physical Stage 14 write testing is
restricted to V1.3. RF/ADC, generic bootloader replacement, bad-block relocation
recovery and other board profiles remain explicitly unverified.

## Physical configuration persistence probe

`tools/test_stage14_admin_persistence.py --target IP --known-hosts FILE` uses
the original admin WebSocket save protocol, stores a private pre-test snapshot
under ignored backups/, and changes only the receiver name. Add `--restore`
with the same target/snapshot to restore it. The helper prompts privately for
an admin password only if the server requires one. It refuses the protected
reference. Run it after SDR web services are ready, then reboot and compare
the persisted receiver setting. Snapshots are not reports or release artifacts.
`verify --target` recognizes Diagnostic and checks that WebSDR is stopped;
HTTP/WebSocket health is checked when the active role is SDR.

V1.2 fresh builds also require the exact qualified bootstrap page at the
profile's boot-script artifact_source path, in addition to its local BootGen
reference. A newly generated script with another header timestamp is not silently
substituted for a matched, preserved NAND bootstrap page.
