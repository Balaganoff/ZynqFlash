# ZynqFlash Installer 1.0

[Russian guide](README.ru.md) | [Technical notes](docs/INSTALLER_1_0.md) | [Bench results](reports/INSTALLER_1_0_BENCH.md)

ZynqFlash installs and recovers Linux on supported Antminer S9 XC7Z010 control boards. The universal SD boots an offline installer and verifies the NAND contents after writing. The installed system runs without the card.

The supported DDR configurations are 512 MiB and 1 GiB. The installer selects a profile automatically and qualifies NAND geometry, ECC, fixed offsets and the existing boot chain. The tested 1 GiB board marked V1.18 uses the V1.2 profile.

| System | Contents |
| --- | --- |
| Linux + SDR | FPGA eRadioSDR v0911, ADC driver, WebSDR, network and SSH. |
| Minimal Linux | Buildroot, networking, SSH and basic system services. |
| Linux + Developer | Minimal plus GDB server, strace, tcpdump, make and peripheral diagnostics. |

## Write and boot the installer SD

1. Verify the SHA-256 of the compressed image against SHA256SUMS. On Windows use **Get-FileHash -Algorithm SHA256**. On Linux use **sha256sum -c SHA256SUMS**.
2. Decompress the image and write the resulting .img to the whole SD. This erases the selected card. On Windows use a disk image writer. On Linux identify the target with **lsblk**, unmount its partitions and use **sudo dd if=installer.img of=/dev/sdX bs=4M conv=fsync status=progress**. Use a card of at least 4 GB. Expand the data partition for room for multiple backups.
3. Power off, insert SD, set the jumper to SD and switch on. Use the UART menu at 115200 8N1 or HTTP at the DHCP IPv4 address shown on UART. The mDNS name is zynqflash-installer.local on clients where mDNS works. Use a trusted local network.
4. Save any needed backups. Pick an image and confirm the installation. The existing NAND system and user data are replaced. Wait for successful NAND readback before powering off.
5. Remove SD, switch the jumper to NAND and power on.

## Access, data and recovery

Set the individual root password with **passwd** on the NAND UART console. On the SD installer, enter the UART service shell through menu item 7 and use **zynqflash-ssh-password**. Use **zynqflash-ssh-key** to register a public key. SSH is available from the active Ethernet subnet. An empty password is rejected. Type **exit** to return from the service shell.

The installer can create, verify, download and restore NAND backups. Keep the SD transaction directory after a failure. The installer reports the original error and any rollback result. Recovery validates the backup checksums, hardware profile and bad-block layout. See the [recovery guide](docs/RECOVERY.md) for the expert RAM recovery path.

The NAND data volume preserves device and WebSDR settings, user files and authorized SSH keys. Temporary files, sockets and bounded logs use RAM. The system retains host keys and the entropy seed. See the technical notes for wear policy and measurement limits.

WebSDR can serve both receiver and admin pages without RX frames. Real reception needs an AD9226 and a functional radio path. The earlier board 00 test confirmed hardware reception and attenuator operation. See the physical report for the scope of each test and the status of the latest image.
