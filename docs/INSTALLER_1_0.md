# Installer 1.0 technical notes

The universal image preserves the existing boot chain and uses two DDR configurations. The boot script selects its FIT before Linux starts. The installer further verifies the profile against measured memory, the MTD geometry and ECC and the detected Micron NAND. In the SD installer, an unknown boot-chain fingerprint is recorded as `unknown_boot_chain_preserved` and does not block installation. NAND read errors still fail preflight. Existing FSBL/FPGA/U-Boot, environment and BBT protection, package hashes, backup verification and slot readback remain enforced. The known V1.2 chain still selects the UBIFS catalog; its preserved bootstrap script must match the package. Other callers of the NAND engine retain strict fingerprint checks by default.

A successful write/readback verifies stored contents. It does not prove that an unknown U-Boot uses the expected kernel/DTB offsets, image format and boot arguments. Cold boot without SD must be checked separately. No unknown boot chain has been physically qualified by this policy change.

Release 1.0.1 packages the user-tested corrected image as `.img.gz`. The uncompressed image SHA-256 is `3ec323b1fd008591f0b961733149ad0bf93592403ea85f3bc368f133178f1b26`; it matches the image rebuilt from the original release and the three corrected installer FITs. The user confirmed that this image works. This confirmation does not extend the earlier bench measurements to every bootloader or hardware revision. Installed firmware packages, kernel, DTBs, BOOT.BIN and BOOT.SCR are unchanged.

The image was repackaged from the supplied ZIP by `scripts/package-tested-image.py`, which validates the exact raw image hash and then verifies gzip decompression. The completed one-off publishing workflow has been removed; the packaging script remains available for reproducing the archive. The image payload remains the tested Installer 1.0 build with the boot-chain fix.

## Progress and transactions

The API reports actual bytes for the package hash, NAND backup, backup verification and system volume readback. For destructive UBI installation the counter is the number of eraseblock positions already traversed, including skipped bad blocks, multiplied by eraseblock size. Its denominator is the entire root MTD partition. It does not represent payload bytes programmed. Restoration credits each root or boot region after its readback passes. The overall scale gives equal weight to the ordered workflow checkpoints for the chosen operation. This represents completion of the documented workflow. Stages without a reliable counter display their activity without an animated percentage. The overall scale reaches 100 only after success.

The transaction directory on SD contains JSONL, command diagnostics and errors. The filesystem lock is shared by the independent web and UART processes. Reinitialization runs from a detached RAM root. It does not attach the abandoned UBI image before formatting. The old mixed-image-sequence warning is consistent with that previously attempted attach. A warning on the newly formatted image would be a separate failure and is not suppressed.

The earlier 2B and 01 traces both report a conflicting erase-counter header at PEB 1152. In the 2B trace it carries sequence 345759260 while attach expects 1113221046. The valid UBI magic and VID/data offsets in the header identify old UBI metadata, and the warning occurs before the installer announces programming. This locates the failure in the preliminary attach. The trace alone cannot establish which previous writer left that header.

### Measured installation and boot times

On the 1A test board (512 MiB DDR, 256 MiB Micron NAND), Linux + SDR installation took about **4 min 25 s** from submission to successful NAND verification. The table shows elapsed time from submission when each phase was first observed. The status API was sampled about every four seconds, so boundaries are approximate.

| Phase | First observed |
|---|---:|
| Package SHA-256 and preflight | 0:00 |
| Read NAND to create the backup | 1:28 |
| Verify backup integrity | 3:20 |
| Reinitialize NAND and write the system volume | 3:32 |
| Read back the system volume | 3:48 |
| Write and verify boot components | 4:04 |
| Apply settings and close NAND volumes | 4:20 |
| Verified success | 4:25 |

On the subsequent cold NAND boot with the SD removed, the WebSDR home and administration pages both responded with HTTP 200 after **32.8 s**, measured from the first captured UART byte. The FPGA startup retried while waiting for RX frames. The HTTP measurement verifies service availability. Installation and boot times vary with the card, firmware choice and hardware. Time spent physically moving the jumper and removing the SD card is excluded.

## Persistent and volatile storage

| Paths or services | Storage policy |
|---|---|
| /data/config, /data/websdr, user application directories | UBIFS, persistent. The mount uses noatime. |
| Root password, host keys, seedrng state | NAND root filesystem, persistent. Noatime suppresses read-driven metadata updates. Seed rotation at boot is intentional. |
| /run, /tmp, PID files, sockets and DHCP runtime state | RAM. |
| /var/log, /var/cache | Separate bounded tmpfs mounts, prepared before syslog starts. WebSDR rotates its application log within this RAM storage. |
| NTP | Clock discipline and PID are runtime state. Deliberate system seed and configuration updates remain persistent. |
| Installer transactions and backups | SD ext4. |

The initial configuration copy skips symlinks already pointing into /data and copies only missing entries. No periodic configuration migration is introduced. SQLite and application-specific histories require workload evidence before changing their durability or journal mode.

The baseline on an experimental 1 GiB SDR board showed 1,776 physical eraseblocks and an aggregate erase count of 49,908 both before and after a 60-second idle interval. This counter measures erase cycles and does not establish a page write rate. Repeat this measurement on the same board after booting the final package.

On that baseline, /var/run, /var/lock and /var/spool resolved into RAM. The NTP configuration had no drift-file directive. The cron start marker and seedrng state existed on the root filesystem. A search under /data and /var/lib found no SQLite database on the idle SDR profile. This is a path inventory and does not establish the write behaviour of optional workloads.

After the final SDR payload booted from NAND on the same board, a 60-second idle run showed 1,776 physical eraseblocks and an aggregate erase count of 51,709 at both endpoints. The absolute counts differ because NAND was rewritten between the tests. Both idle intervals had zero erases. UART confirmed distinct RAM mounts for logs and cache and noatime on both NAND volumes. The counters do not quantify a reduction in NAND page writes.

## Assembly

Run **scripts/build-sd-installer-image.sh ARTIFACTS BOARD_INPUTS OUTPUT universal** on Linux or WSL2. The GitHub workflow builds the userspace and kernel and accepts the separately supplied private board inputs. Test copies, private access files and host keys belong only to the physical card.
