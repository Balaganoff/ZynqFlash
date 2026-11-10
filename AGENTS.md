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

Stage 14 final physical acceptance (2026-11-10): Linux and SDR installation,
readback and cold NAND boot without SD passed on V1.3. SDR SSH, HTTP main/admin,
SND/WF/admin WebSocket, settings persistence, Diagnostic/SDR switching and real
SSH snapshot recovery to Linux followed by SDR reinstall passed. Final cold
trace: logs/stage14-sdr-final-cold-boot-20261110.bin. BOOT_MODE=4, no mmcblk,
ECC failures zero, original receiver name and user probe retained. V1.3 is left
running SDR at .55:8073, SOFTWARE TEST SOURCE; V1.2 was not modified.
Release gate is complete. Stable 0.3.0 may be published after CI passes.
RF/ADC and full bootloader replacement recovery remain unverified.
