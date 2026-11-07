# Stage 12 — runtime audit and safe WebSDR roles

Date: 2026-11-07. Board `root@192.168.1.53`. SSH was performed through `tools/sshctl.sh` with BatchMode and strict host-key checking. No reboot, NAND raw/MTD operation, SD operation, or FPGA reconfiguration occurred.

## Read-only baseline

Snapshot: `logs/stage12-readonly-audit.txt`, SHA256 `6f02af904c1c1f04b22dd4f71ad09cbd3e0122bb41b2c913e2bb7f217df6aba3`.

- Linux `5.15.36-xilinx-v2022.2-dirty`; cmdline root `ubi0:rootfs`, UBIFS mounted `rw`.
- `/proc/mtd`: `mtd0` 32 MiB boot-area; `mtd1` 0x0df20000 UBI. No `/dev/mmcblk0`; SD absent.
- Linux `MemTotal=1026248 kB`; `MemAvailable` about 962 MiB.
- `eth0=192.168.1.53/24`, gateway `192.168.1.1`.
- Dropbear process is `/usr/sbin/dropbear -s -R`; `-s` disables password login. SSH key login was successful with strict host identity.
- FPGA manager state `operating`; this does not establish the active bitstream hash or radio-path capability.
- `/usr/bin/websdr.bin` SHA256 `1647046065de8c58f8cbe5f9e8808ae9195a50db292905d66156078bdefaa0bc`.
- `/opt/websdr/bin/led-controller` SHA256 `e85ad8c1c53869474d37de8ce1e7256ca7df21cf68e70b2d0658f97b71baa4b1`.
- `/etc/init.d/S97leds` SHA256 `c7a0806067ead7470ad4a17e7d88e7b35ea20322c7dee26ec630cbd036dbf425`.
- Before profile integration `/etc/init.d/S98websdr` SHA256 `c43da2f33b4ea4152c124d51846a52e506f3ae62665110e13ec9f56180db8f2f`.
- HTTP root and `/admin` returned 200. `admin_password` in `/etc/websdr/admin.json` is blank; app policy allows passwordless admin only from its detected local subnet. This does not certify Internet/firewall/router configuration.
- `WEBSDR_TEST_SOURCE=1` was verified in the running app environment. Frontend/backend remain explicitly synthetic: no ADC, RF, or TX.

## Backup and deployment

Before modifying init/profile files, read-only configuration was archived from the device to `backups/stage12-pre-profile/stage12-pre-profile.tar.gz`; its SHA256 is `04a6c25c871933a41cd53f433e900362ec3d3014ca87163f7b5dd4afed07cbbc`. The archive contains `S97leds`, prior `S98websdr`, admin/websdr config and all five previous profile JSONs. Original files remain available locally.

Stage payload: `build/stage12/profile-deploy/websdr-profile-stage12.tar.gz`, SHA256 `27cb02939909f81c2b85356fd288f62bd0009046ed5c33a6a0b139ac43403d43`. The same hash was checked on the board before extraction. Board lacks OpenSSH SFTP server, so file transfer used `scp -O` (legacy SCP); the first default SCP/SFTP attempt failed and transferred no file. Profile files and scripts were extracted under `/etc` and `/usr/sbin`; no application binary/library was changed.

New board hashes:

- `S98websdr`: `5fa71d68eeb33aa5686ee92a097c813c26600d8e819fcbcdf120bb595b9bf6db`.
- `websdr-profile`: `35f006307292144cdec9d30f0c9184f51b1922d91acfccd3cb227417b18fcdec`.
- Five profile JSON hashes match Buildroot overlay and are recorded in the deployment snapshot.

## Role manager behavior and tests

`/usr/sbin/websdr-profile {list|status|select NAME}` is allowlisted; profile selection is root-only, atomically persisted at `/etc/websdr/active-profile`, and synchronizes the filesystem. `S98websdr start` reads that selector; absent state defaults to the existing `sdr` role. Diagnostic mode keeps base network/SSH/LED services and intentionally skips WebSDR. Stop now waits up to 10 seconds for the supervisor and reports failure rather than racing a restart.

Supported roles:

- `sdr`: original WebSDR, explicit synthetic source, `NO ADC/RF`; no SDRDMA module or TX activation.
- `diagnostic`: base network/SSH/logging/LED, WebSDR stopped.
- `analyzer`: unavailable, no analyzer application or verified IQ input.
- `transceiver`: unavailable, no RF hardware and TX disabled.
- `home`: unavailable, no home-automation device/application bundle.

Offline: `python3 -m unittest discover -s tests -v` passed **24/24**; `sh tests/test_stage11_service.sh` passed after adding configurable network-wait timing for deterministic service testing. Tests cover both role transitions, rollback after failed SDR start, refusal of unsupported roles without state change, diagnostic startup guard, test-source env, bounded logs and service stop.

Physical role-switch test: selected `diagnostic`; supervisor and `/usr/bin/websdr.bin` stopped, localhost 8073 refused connections, and LED controller was commanded to system-ready. Then selected `sdr`; HTTP 8073 and `/admin` returned 200, profile status was active, and `/proc/<pid>/environ` contained `WEBSDR_TEST_SOURCE=1`. UBIFS free space remained about 154,292 KiB. Final persistent active profile is `sdr`.

This proves safe software role switching on the current board. It does not implement analyzer, home automation, RF receive, actual IQ, or transmit. Exact command results are retained in the Stage12 logs.

## SDRDMA status at this stage

A read-only query after the profile deployment found no `/dev/sdrdma`, no loaded modules, and no SDRDMA-named interrupt in the current Buildroot. The historical Stage 5 report records a receive-window experiment, but it does not establish IQ format, sample rate, or RF/ADC provenance. The current image therefore has no active SDRDMA data path. I did not load the historical module or touch FPGA/DMA: its lifecycle and ABI risks are documented in `SDRDMA_RESEARCH.md` and `SDRDMA_PHYSICAL_TEST.md`. This is an explicit hardware-integration blocker, not a WebSDR software-mode failure.

## Stage 12 local verification

`python3 -m unittest discover -s tests -v`: 24/24 passed, including profile state transitions and failed-start rollback. `sh tests/test_stage11_service.sh` passed; shell syntax check passed for the supervisor. The independent ZynqFlash subset passed 11/11. These are host-side automated checks; only role switching, HTTP recovery, test-source process state and the read-only inventory above were exercised on the physical board.
