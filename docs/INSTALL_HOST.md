# Host setup for ZynqFlash

ZynqFlash is a universal Linux/SDR platform for supported Zynq-7010 boards.
The installer can start from a stock NAND system using its qualified UART/U-Boot
RAM bootstrap; no historical eRadioSDR/PYNQ/Altminer card is needed. The normal
installation target is Linux or SDR, not a restored mining system.

## Linux

Use Python 3.10 or later, OpenSSH client and the serial hardware extra. On Ubuntu:

```sh
sudo apt update
sudo apt install python3 python3-venv openssh-client psmisc
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install '.[hardware]'
python3 zynqflash.py --help
python3 zynqflash.py install --help
```

The serial device must be accessible to your account. On distributions using
`dialout`, add the account to that group and log in again:

```sh
sudo usermod -aG dialout "$USER"
ls -l /dev/serial/by-id/
```

Connect board power, Ethernet and a compatible 3.3 V TTL USB-UART adapter
(TX/RX/GND). Select the adapter by its stable USB serial identifier. Close other
serial terminals first. Do not substitute an RS-232 voltage-level cable.

Run from the project checkout. Private repository access is necessary to obtain
private source and published firmware. NAND backups stay on this host;
retain enough disk space for complete NAND main+OOB snapshots and packages.
Ready-package installation needs no cross compiler, kernel source or manual
kernel/DTB/UBI/FIT preparation. Custom Buildroot configuration changes are build
time operations and require a matching firmware package.

## Windows through WSL2

In administrator PowerShell, install WSL and Ubuntu if absent:

```powershell
wsl --install -d Ubuntu
wsl --update
wsl --list --verbose
```

Use WSL2. Install `usbipd-win` following Microsoft's current USB connection
guide. With the adapter plugged into Windows, list devices and share the
selected adapter (the bind operation requires administrator PowerShell):

```powershell
usbipd list
usbipd bind --busid BUS-ID
usbipd attach --wsl --busid BUS-ID
```

Keep a WSL terminal open. Inside Ubuntu, use the Linux setup above and confirm
the USB adapter appears under `/dev/serial/by-id`. Run ZynqFlash inside WSL,
with its files/backups in the Linux filesystem. While attached to WSL, the
adapter is unavailable to Windows serial applications. Reattach after unplug
or Windows restart when necessary. Confirm the board's LAN address is reachable
from WSL before installation; host firewall/network configuration can affect
SSH connectivity.

These host instructions follow [Microsoft WSL installation](https://learn.microsoft.com/en-us/windows/wsl/install)
and [Microsoft USB device connection](https://learn.microsoft.com/en-us/windows/wsl/connect-usb).
Windows/WSL2 hardware flashing has not been physically tested in this project.


## Optional custom components

The standard ready kits do not compile software on the owner's machine.
When `install --components` requests software missing from a ready kit, ZynqFlash
builds a matching Buildroot root filesystem automatically. Kernel, DTB and
bootloader inputs are reused from the verified kit. The Buildroot commit and
Bootlin SDK archive are pinned; the SDK download is SHA256 checked.

For custom builds on Ubuntu x86-64, install the host build tools once:

```sh
sudo apt install build-essential git rsync cpio file patch perl tar gzip bzip2 \
  xz-utils wget unzip bc device-tree-compiler u-boot-tools libncurses-dev
```

Then use the same installer command with `--components python,mqtt` or
`--config my-linux.config`. Selected components are reflected in the saved
resolved Buildroot configuration; they are not installed into an existing NAND
image. The [Buildroot host requirements](https://buildroot.org/downloads/manual/manual.html#requirement-mandatory)
provide the upstream dependency list. Custom build setup requires a sufficiently
updated Python with `tarfile.data_filter`; standard ready-kit use supports the
CI-tested Python 3.10/3.12 environments.
