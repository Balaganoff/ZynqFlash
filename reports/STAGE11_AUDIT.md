# Stage 11 — physical audit and access

Date: 2026-11-07. Board: Antminer S9 XC7010 V1.2, `root@192.168.1.53`.

## SSH identity

SSH initially presented ED25519 fingerprint
`SHA256:fYwOPvquZexmRSLy62dM7YWSdGIZ+iWptMaJ/ALcK4k`. I did not disable host
key checking or accept it blindly. Using the exclusive UART tool, I reached
the `websdr login:` prompt, logged in as `root` without a password prompt, and
ran `dropbearkey -y -f /etc/dropbear/dropbear_ed25519_host_key`. Its fingerprint
matched the SSH presentation exactly. The verified key was added for
`192.168.1.53` only; a copy of the previous known_hosts file is
`~/.ssh/known_hosts.stage11-pre-verified-key`. Batch SSH with strict host-key
checking then succeeded. No password guessing/reset occurred.

## Read-only base audit before deployment

- Buildroot 2026.08; Linux `5.15.36-xilinx-v2022.2-dirty`, ARMv7, SMP.
- RAM: 1 GiB reported; approximately 970 MiB available at audit time.
- Root filesystem: UBI volume `ubi0:rootfs`, UBIFS, 193.1 MiB total with 184.9
  MiB free before application deployment.
- MTD map: `mtd0` 32 MiB boot area; `mtd1` UBI area about 223 MiB.
- `eth0` at `192.168.1.53`, link 1 Gbps. Dropbear key login works.
- FPGA Manager reported `operating`. No bitstream or FPGA-manager write was
  performed.
- No `/dev/mmc*` or sysfs MMC device was present. SD remained physically absent.
- No WebSDR application was preinstalled; `/etc/websdr/profiles.d` contained
  draft profiles only.

## Configuration backups and deployment space

Before deployment, `/etc/websdr` and `/etc/init.d` were archived locally as
`backups/stage11/predeploy-config-verified.tar.gz`, SHA256
`240b9dc4f08cdb6ba1a784dcbd068d9f8d13c4157c9b22ae13cbb59e8de64996`.
Pre-test config snapshots are `backups/stage11/websdr-config-before-test-tuning.json`
and `backups/stage11/admin-config-before-test-tuning.json`.

The app and dependencies were installed on UBIFS. The init service is now
enabled as `/etc/init.d/S98websdr`; free space after final deployment and reboot
was 151.1 MiB. The app stayed active during repeated browser sessions. The
earlier libunwind-linked binary had crashed during stream setup; the final
test binary excludes that unwind dependency and no longer reproduced the crash.

## Hardware effects

No SD was inserted or mounted; after reboot `/dev/mmcblk0` was absent. No NAND
raw/MTD operations, bootloader or environment changes, or FPGA reconfiguration
occurred. Board writes were limited to WebSDR program/libraries/samples, the
test-source status in `/etc/websdr/websdr.json`, and init-service enablement.
Root password and Dropbear host key remained intact. Reboot was completed and
UART logs are in `logs/stage11-autostart-reboot-uart.bin`.

## Post-reboot measurements

- UART boot transcript: FSBL reports `Boot mode is NAND`, `FPGA Done !`, then
  U-Boot 2022.01; Linux mounts `ubi0:rootfs` as UBIFS. U-Boot's DRAM banner says
  512 MiB, but Linux reports `MemTotal=1026248 kB`, `MemAvailable=962428 kB`,
  and two processors. This memory-size discrepancy remains unresolved.
- `eth0` and Dropbear SSH recovered; `/proc/cmdline` has `ubi.mtd=1` and
  `root=ubi0:rootfs`. HTTP 8073 returned 200; the supervisor and app remained
  running for more than three minutes after reboot and repeated browser tests.
- Root UBIFS reports 193.1 MiB total, 151.1 MiB available. Config SHA256 after
  reboot: `fcf7536d31bfd0b0e76360a1cf7c301ba518c8c62e39ea13aecde85d11f0b8b4`.
