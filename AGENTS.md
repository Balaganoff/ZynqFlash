# Stage 14 — active hardware and development instructions

Active objective: ZynqFlash 0.3, a profile-driven NAND installer for Linux
Buildroot and SDR Receiver, with backup, readback verification and recovery.
Use verified Stage 13 artifacts and reports/STAGE13_NAND_INSTALL_20261109.md.
Stage 12/13 development-only/write restrictions are obsolete for V1.3.

Experimental Antminer S9 XC7010 V1.3 (512 MiB), 192.168.1.55, is authorized
for full reinstallation: SSH, UART, SD, NAND/MTD/UBI/UBIFS, bootloader,
environment, kernel/DTB/FPGA, erases, writes and reboots. No renewed approval
is needed. Perform geometry, ECC/BBT, bounds, package and backup checks as
technical prerequisites. Preserve recovery evidence; never invent raw/OOB ECC.

Reference V1.2, 192.168.1.53, remains strictly read-only, including NAND, SD,
bootloader and FPGA. Software may support writing that board profile, but this
physical reference must never be modified during Stage 14.

V1.3 UART: /dev/serial/by-id/usb-FTDI_FT232R_USB_UART_A5069RR4-if00-port0,
115200 8N1, FT232R serial A5069RR4. Rediscover by serial after disconnects;
never assume ttyUSB0 identifies this board. Cold power cycling requires the
owner's physical action; ordinary SSH/UART reboot is authorized.

Stage 13 verified cold NAND boot without SD, FSBL/U-Boot NAND reads,
Buildroot UBIFS root, SSH/UART, eRadioSDR autostart and main/admin HTTP 200.
BOOT_MODE=0x4. RF/ADC remains unverified; SOFTWARE TEST SOURCE is explicit.

Publish source, profiles, Buildroot configs/scripts, tests, CI and release notes
to private Balaganoff/ZynqFlash. Do not publish credentials, SSH keys, unique
secrets, user-data dumps, or NAND/SD backups. Target release 0.3.0 only after
physical Linux and SDR install/boot verification; verify CI Python 3.10/3.12.
Record meaningful implementation and hardware milestones in project and Git.

Stage 14 progress (2026-11-09): the new ZynqFlash flash command physically
installed Linux on V1.3; kernel/DTB and logical UBIFS readback passed, NAND
warm boot and SSH passed without SD, and WebSDR is absent from Linux. A V1.2
package against V1.3 was rejected before any write. Complete V1.3 ECC-aware
main+OOB backups are under backups/stage14/. V1.3 was sent clean poweroff for
the owner's required Linux cold cycle. UART capture is waiting; no cold Linux
trace has arrived yet. Do not claim Stage 14 complete or tag 0.3.0: Linux cold
boot, automatic Linux-to-SDR RAM transition, SDR install and its network/
persistence/reboot/cold tests remain. SDR package is built locally under
build/stage14/v13-sdr/. Source is published on private GitHub branch
feature/stage14-zynqflash-0.3; first Python 3.10/3.12 CI passed. See
reports/STAGE14_VALIDATION.md for evidence and pending tests.
