# ZynqFlash Installer 1.0

[Русский](README.ru.md) · [Documentation](docs/README.md) · [Current status](docs/PROJECT_STATUS.md) · [Hardware test report](reports/INSTALLER_1_0_STAGE_REPORT_RU.md)

[Download the corrected universal SD image — release 1.0.1](https://github.com/Balaganoff/ZynqFlash/releases/tag/v1.0.1). This image no longer stops installation solely because the existing NAND boot-chain SHA-256 is unknown. The user confirmed that this exact corrected image works. The firmware payloads are unchanged.

**MAC address notice (2026-12-11):** Installer image 1.0.1 has **not yet been rebuilt with automatic unique MAC provisioning**. Installed boards can use a shared U-Boot default address. Until an updated image is available, assign a different persistent MAC to each board using the [UART workaround and script](docs/MAC_ADDRESS_WORKAROUND.md). Runtime MAC replacement and DHCP were verified; reboot persistence after this workaround has not yet been tested.

ZynqFlash installs and recovers Linux on Antminer S9 control boards with a Zynq XC7Z010. One bootable SD card serves both 512 MiB and 1 GiB DDR configurations. Installation works offline, verifies the written NAND, and leaves a system that boots without the card.

| System | Contents |
| --- | --- |
| Linux + SDR | eRadioSDR v0911 FPGA, AD9226 driver, WebSDR, network services and SSH |
| Linux + Developer | Ethernet, DHCP, SSH, GPIO and I²C diagnostics, devmem, GDB server, strace, tcpdump and GNU Make. |

Both include curl, wget, htop and automatic time synchronization when a time server is reachable. The installer offers an English UART menu at 115200 8N1 and a web UI with English and Russian. It can create, verify, download, restore and delete NAND backups. Operations continue if the browser closes.

## Hardware and test results

| Configuration | Bench evidence |
| --- | --- |
| V1.3, 512 MiB | Tested with Micron 256 MiB NAND. On board 00, the universal SD selected V1.3, then installed and restored SDR with readback. Audio, waterfall and the attenuator LEDs worked with an AD9226. Earlier 1A and 2B tests qualified alternative factory boot chains. |
| V1.2, 1 GiB | Tested on board 01 and on board 4D with an existing UBIFS boot script. On 4D, automatic layout selection and NAND installation passed in earlier bench tests. WebSDR and the attenuator LEDs worked without an ADC. |
| V1.18, 1 GiB | The tested board used the V1.2 profile. SDR installation, NAND boot and recovery were verified in an earlier cycle. |

The SD installer checks DDR, NAND model and geometry, ECC and partition layout. A different existing bootloader SHA-256 does not block installation: FSBL/FPGA/U-Boot are preserved and an unknown chain is recorded in the transaction log. Its ability to boot the new system without SD requires a post-installation check; hardware compatibility alone does not establish this. The known V1.2 fingerprint still selects UBIFS boot, and the preserved boot script is verified separately.

## Write the SD card

Use a card of at least 4 GB. A 32 GB card gives more room for backups once the data partition is expanded. Writing the image erases the selected card. Obtain the image and checksum from a trusted source.

### Windows

1. Run `Get-FileHash -Algorithm SHA256 .\ZynqFlash-Installer-1.0.1-universal.img.gz` in PowerShell and compare the result with `SHA256SUMS`.
2. Extract the `.img` with [7-Zip](https://www.7-zip.org/).
3. Open [Win32 Disk Imager](https://sourceforge.net/projects/win32diskimager/), select the extracted image and confirm the drive letter by checking the SD capacity in Disk Management. Select **Write**.
4. Use **Verify Only** with the same image and SD selected before expanding the data partition. If the installed version lacks this option, read an image-sized range back with a disk imaging tool and compare its SHA-256 with that of the extracted image. Eject the card safely.

### Linux

```sh
sha256sum -c SHA256SUMS
gzip -dk ZynqFlash-Installer-1.0.1-universal.img.gz
lsblk -o NAME,PATH,SIZE,MODEL,TRAN,MOUNTPOINTS
```

Check the SD model and capacity, then unmount its mounted partitions. Replace `/dev/sdX` with the whole SD device, for example `/dev/mmcblk0`.

```sh
sudo dd if=ZynqFlash-Installer-1.0.1-universal.img of=/dev/sdX bs=4M status=progress conv=fsync
sudo cmp -n "$(stat -c %s ZynqFlash-Installer-1.0.1-universal.img)" ZynqFlash-Installer-1.0.1-universal.img /dev/sdX
```

Compare before expanding the ext4 partition. Leave the start of both partitions unchanged.

## Install, back up and connect

1. Power off, insert the card, set the boot jumper to SD and switch on. Use UART or open the DHCP IPv4 address shown on UART. Where mDNS works, use `http://zynqflash-installer.local/`. Use the installer on a trusted LAN.
2. Save and verify a backup if you need the existing data. Choose a system and confirm the installation. Installation reinitializes the NAND system and user data.
3. Wait for successful NAND readback. Power off, remove the SD, set the jumper to NAND and power on.
4. Configure SSH from the NAND system's UART console: install your public key using `zynqflash-ssh-key`, or set a root password and enable password authentication as shown below.
5. For recovery, boot from SD again, choose a backup for the same board and wait for the integrity check and NAND readback. Preserve the transaction directory on the SD if an operation fails.

User and receiver settings are stored in NAND under `/data`. System logs and caches use bounded RAM filesystems. NAND mounts use `noatime`.

## Root password and SSH

**No root password is set by default.** The physical UART root console opens without a password. This does not enable SSH with an empty password: password login is initially locked until you set your own password. Configure access before using SSH and keep the UART console physically protected.

- **SD installer:** choose UART menu **7 — Root maintenance shell**, then run `zynqflash-ssh-password`. This sets the root password and saves it on that SD for later installer boots. Alternatively, run `zynqflash-ssh-key` to install your public key. Installer SSH is limited to the local eth0 subnet.
- **Installed NAND system:** SSH defaults to public-key authentication (`DROPBEAR_ARGS="-s"`). Use `zynqflash-ssh-key`, or set your own password and enable password authentication with the following commands in its UART console. The installer SD password is not automatically copied into a freshly initialized NAND system.

```sh
passwd
sed -i 's/^DROPBEAR_ARGS="-s"$/DROPBEAR_ARGS=""/' /etc/default/dropbear
/etc/init.d/S50dropbear restart
```

Enter the new non-empty password twice when `passwd` asks. The two following commands enable SSH password authentication and restart the SSH service.

Connect from your computer with `ssh root@<board-IP>`. Set an individual password for security; there is no shared factory password.

## Known limitations

- An AD9226 is required for hardware radio reception. WebSDR and its administration page can still open without ADC frames.
- Cold RX initialization can occasionally stall. One test on 00 needed an SDR service restart. Subsequent cold boots, including after recovery, produced audio automatically.
- The idle NAND audit measured zero erases before and after the changes on one SDR board. It did not quantify page writes or cover both profiles under load.
- The installer image was released on GitHub. The eRadioSDR author granted permission to use v0911 in this project; separate third-party license and corresponding-source obligations still apply. [Upstream credits](docs/UPSTREAM.md) · [Build instructions](docs/SD_INSTALLER_1.0.md).

## Upstream projects

Donor project: [eRadioSDR by Евгений RV9C](https://espradio.duckdns.org/eradiosdr/). The author publicly agreed to use v0911 in ZynqFlash. See [component credits, licenses and distribution status](docs/UPSTREAM.md).

## Installer screens

![Installer web interface on Antminer S9 V1.3](docs/images/installer-web.png)

![Actual UART menu output captured on Antminer S9 V1.3](docs/images/installer-uart.png)
