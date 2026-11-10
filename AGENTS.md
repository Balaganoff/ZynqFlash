# Stage 16 — active platform and hardware instructions

Active objective: evolve ZynqFlash as a universal Linux/SDR platform for
Zynq-7010, including modular peripheral services, FPGA profiles, persistent
storage, and future transceiver interfaces. Keep the completed Stage 15
stock-board installer working; stock NAND is a supported installation source,
not a supported destination for restoring mining firmware. Do not add
factory-mining rollback to user menus or primary operating instructions.
Preserve NAND backups, Linux/SDR image recovery, emergency bootloader/device
recovery mechanisms, and factory-dump analysis for compatibility work.
Continue in `stage16-universal-platform`; retain Stage 15 as preserved history.

Experimental Antminer S9 XC7010 V1.3 (512 MiB), 192.168.1.55, is authorized
for Stage 16 NAND/MTD/UBI/UBIFS and SD changes, erases, writes and reboots as
specified in the active task. Preserve FSBL, FPGA, U-Boot, environment and BBT
when the current Stage 16 storage task requires it. Perform geometry, ECC/BBT,
bounds, package and backup checks as technical prerequisites. Preserve recovery
evidence; never invent raw/OOB ECC.

Reference V1.2, 192.168.1.53, remains strictly read-only, including NAND, SD,
bootloader and FPGA. Software may support writing that board profile, but this
physical reference must never be modified during Stage 15.

V1.3 UART: /dev/serial/by-id/usb-FTDI_FT232R_USB_UART_A5069RR4-if00-port0,
115200 8N1, FT232R serial A5069RR4. Rediscover by serial after disconnects;
never assume ttyUSB0 identifies this board. Cold power cycling requires the
owner's physical action; ordinary SSH/UART reboot is authorized.

Stage 13 verified cold NAND boot without SD, FSBL/U-Boot NAND reads,
Buildroot UBIFS root, SSH/UART, eRadioSDR autostart and main/admin HTTP 200.
BOOT_MODE=0x4. RF/ADC remains unverified; SOFTWARE TEST SOURCE is explicit.

Publish source, profiles, Buildroot configs/scripts, tests, CI and release notes
to private Balaganoff/ZynqFlash. Do not publish credentials, SSH keys, unique
secrets, user-data dumps, or NAND/SD backups. Target release 0.4.0 only after truthful physical installation validation;
verify CI Python 3.10/3.12 and document Linux/Windows WSL2.
Record meaningful implementation and hardware milestones in project and Git.

Stage 14 final physical acceptance (2026-11-10): Linux and SDR installation,
readback and cold NAND boot without SD passed on V1.3. SDR SSH, HTTP main/admin,
SND/WF/admin WebSocket, settings persistence, Diagnostic/SDR switching and real
SSH snapshot recovery to Linux followed by SDR reinstall passed. Final cold
trace: logs/stage14-sdr-final-cold-boot-20261110.bin. BOOT_MODE=4, no mmcblk,
ECC failures zero, original receiver name and user probe retained. V1.3 is left
running SDR at .55:8073, SOFTWARE TEST SOURCE; V1.2 was not modified.
Stage 14 stable 0.3.0 is published. Its completed release gate is historical;
Stage 15 needs its own gate and factory-environment evidence.
RF/ADC and full bootloader replacement recovery remain unverified.

Factory NAND installation remains supported through the tested Stage 15
bootstrap: the tool may inspect the original bootloader and load its own RAM
installer. Do not expose restoration of factory mining software as a user
workflow. Factory NAND captures and analysis tools are historical compatibility
artifacts and must remain local unless explicitly sanitized; never publish
credentials, keys, user data, or NAND/SD backups.

Stage 15 physical factory-to-Linux and factory-to-SDR validation is historical
evidence that stock-board installation works. It is not a reason to restore
mining firmware during normal platform use. V1.2 remains strictly read-only.
