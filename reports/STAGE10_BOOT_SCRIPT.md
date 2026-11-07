# Stage 10 — NAND automatic boot script

Date: 2026-11-07

## Result

The default U-Boot NAND script hook now loads Buildroot automatically from
NAND. This was verified with the SD inserted and again on a cold start after
the user physically removed the SD. The details below retain the preparation
and write evidence; the final no-SD verification is recorded at the end.
Only one 2048-byte NAND page was programmed for the script. No erase, saved
environment update, bootloader replacement, SD write, or FPGA reconfiguration
was performed in Stage 10.

## U-Boot boot flow

### Confirmed by captured target output

- U-Boot: `2022.01`, build date `2022-09-20`.
- The environment load reports `Loading Environment from NAND...` and then
  `bad CRC, using default environment`; `printenv` therefore exposes compiled
  defaults, not a valid saved environment.
- `bootcmd=run distro_bootcmd`.
- Captured `boot_targets` begins `nand jtag mmc0 mmc1 qspi nand nor usb0 usb1
  pxe dhcp` (NAND appears twice in the captured list).
- `bootcmd_nand=nand info && nand read ${scriptaddr} ${script_offset_f}
  ${script_size_f} && ... source ${scriptaddr}`.
- Defaults: `script_offset_f=9c0000`, `script_size_f=0x40000`,
  `scriptaddr=0x3000000`.
- The captured U-Boot session successfully used `ubi part ubi`,
  `ubifsmount ubi0:rootfs`, `ubifsload` for `/boot/zImage` and
  `/boot/websdr.dtb`, then `bootz` with the `ubi0:rootfs` root arguments.

These values are recorded in `logs/stage9-uboot-printenv.bin`,
`logs/stage9-uboot-env-read.bin`, `logs/stage9-reboot-to-uboot.bin`, and
`reports/NAND_INSTALL.md`. The generated boot target list is also assembled at
runtime from the Zynq boot-mode target; the target capture is the authority for
the board's current order. Xilinx's pinned U-Boot source defines the NAND
script read/source path and its generic target ordering ([`zynq-common.h` at
the pinned revision](https://github.com/Xilinx/u-boot-xlnx/blob/b31476685debf5512ed0d4e8000fa5167a22f530/include/configs/zynq-common.h)).

### Compiled environment ranges recovered from the installed U-Boot image

The exact environment settings were recovered from the extracted U-Boot
partition, rather than inferred from a generic defconfig:

1. `build/stage5/boot-extract/manifest.txt` identifies BootGen partition 2 at
   file offset `0x21b300`, size `966664`, load address `0x04000000`.
2. The extracted partition SHA256 is
   `57f7f59c4c9d22820858f236be81ab328443d6f95e27737c0c914025f66dd376`.
   Its bytes match the same range in `nand-full-raw-oob.bin` exactly. The raw
   NAND capture also contains the U-Boot version string reported at the live
   UART prompt (`U-Boot 2022.01 (Sep 20 2022 - 06:35:33 +0000)`).
3. At partition file offset `0x0a51b0` is a compiled NAND environment location
   entry. Its name pointer `0x040c23ed` resolves using the BootGen load address
   to file offset `0x0c23ed`, the string `NAND`. The source-defined
   `nand_env_location` layout has `erase_opts.length` then `erase_opts.offset`;
   the corresponding values in this object are `0x20000` and `0x00e00000`.
4. At `0x0a51e0`, a second location entry points to `redundant NAND` at file
   offset `0x0c23e3`; its length and offset are `0x20000` and `0x00e40000`.

This table matches the pinned Xilinx `env/nand.c` initializer: the entries are
named `NAND` and `redundant NAND`, and their fields are initialized from
`CONFIG_ENV_RANGE`, `CONFIG_ENV_OFFSET`, and `CONFIG_ENV_OFFSET_REDUND`. The
same source defaults `CONFIG_ENV_RANGE` to `CONFIG_ENV_SIZE`. Captured
`Environment size: 5851/131067 bytes` reports 131067 data bytes; the redundant
format adds a 4-byte CRC and 1-byte active flag, yielding 131072 bytes total,
consistent with the table's `0x20000` length. References: [pinned
`env/nand.c`](https://github.com/Xilinx/u-boot-xlnx/blob/b31476685debf5512ed0d4e8000fa5167a22f530/env/nand.c),
[`include/nand.h`](https://github.com/Xilinx/u-boot-xlnx/blob/b31476685debf5512ed0d4e8000fa5167a22f530/include/nand.h),
and [`include/env_internal.h`](https://github.com/Xilinx/u-boot-xlnx/blob/b31476685debf5512ed0d4e8000fa5167a22f530/include/env_internal.h).

Exact primary/redundant ranges are therefore `[0x00e00000,0x00e20000)` and
`[0x00e40000,0x00e60000)`. They do not overlap the script read window
`[0x009c0000,0x00a00000)`; the nearest environment start is 4 MiB after that
window ends. `tools/analyze_uboot_nand_env.py` reproduces the binary parsing and
checks those ranges against the script slot. The source `xilinx_zynq_virt`
defconfig is not being used as proof. A U-Boot `.config`, ELF symbol table and
linker map are not present locally; the compiled location table in the exact
partition supplies the required values directly.

The saved environment CRC is bad and defaults are active. Neither `saveenv` nor
any environment write has been performed; do not run `saveenv`.

## Candidate address and backup

U-Boot reads a 256 KiB window beginning at physical NAND offset `0x009c0000`.
With 128 KiB eraseblocks this is block 78, and the full read window covers
blocks 78–79, ending exclusively at `0x00a00000`. This is inside the 32 MiB
boot-area MTD partition, far from the Stage 9 UBI partition (which starts at
`0x02000000`) and from tail BBT candidates (blocks 2041–2047).

The full raw+OOB dumps from 2026-11-04 show all-`0xff` main and OOB bytes in
blocks 78–79. A fresh guarded Linux ECC-path read on 2026-11-07 also returned
262144 bytes of `0xff` for the exact window, with `mtd0/ecc_failures` remaining
0. Blocks 78 and 79 were reported good by the Linux marker scan. This current
read is main-area only; preserve the separate historical raw+OOB segment at
`backups/2026-11-07/boot-script-blocks-78-79-prewrite-raw-oob.bin`:

```text
size   270336 bytes (2 × (128 KiB main + OOB), 64 pages/block)
SHA256 58ad071bac15fc149fc3e57e01d42e74f1fb6edabd5d0c80cfbc453b1a594bbf
```

Both parent captures pass `backups/2026-11-04/SHA256SUMS`. The range evidence
is historical; it must be refreshed with the required guarded diagnostic before
programming. Preserve the backup unchanged.

## Prepared script

Source: `build/stage10/boot-script/boot.cmd`.

The script sets the same two-partition map used by the proven manual boot,
attaches the UBI partition, mounts `ubi0:rootfs`, loads the existing kernel and
DTB to the previously tested addresses, and invokes `bootz` with the known
UBIFS root arguments. It does not alter saved environment, FPGA state, or NAND
partitions.

Generated legacy script: `build/stage10/boot-script/boot.scr`.

```text
boot.cmd:      567 bytes, SHA256 d6a6a6d94442669a712ae6091f67c7afd9ea0812d7ef5421fe1eca3a0b0b35ea
boot.scr:      639 bytes, SHA256 a64fdad192c0b57d595e2f513120fb7ac501930f35011eabb1e3b010157983d0
boot.scr.page: 2048 bytes, SHA256 e57f5f910a9474cb71a4bee378d4c065986526bbf3feca0115a8599b060375d4
```

`mkimage -l` recognizes an ARM legacy script; its header reports a 575-byte
payload with valid header/data CRCs. `boot.scr.page` pads the image with `0xff`
to one 2 KiB NAND page. It is prepared for the standard U-Boot NAND write path,
not raw OOB programming. The measured U-Boot ECC display (`1 bit / 2048-byte
step`) and Linux Micron on-die ECC display differ. A successful script read or
boot does not establish that a future Linux-written image uses compatible ECC.

## One-page write executed (2026-11-07)

The exact target was re-read in U-Boot immediately before programming. U-Boot
read 2048 bytes from `0x009c0000`; they compared equal to an all-`0xff` RAM
buffer. The guarded Linux marker scan had reported blocks 78–79 good. The exact
environment ranges above establish that the selected area is separate from
primary and redundant environment.

| Item | Proposed value |
|---|---|
| Image transferred to RAM | `build/stage10/boot-script/boot.scr.page` |
| Physical NAND offset | `0x009c0000` |
| Length | `0x800` bytes (one 2048-byte page) |
| Physical eraseblock | 78 (block size `0x20000`) |
| Page/OOB policy | U-Boot normal `nand write`, U-Boot-selected Micron on-die path; no raw OOB input |
| Erase | None; precondition is the target page already reads all `0xff` |
| Command executed | `nand write 0x08000000 0x009c0000 0x800` |
| Result | `2048 bytes written: OK` |
| Verification | U-Boot readback to `0x08100000`; `cmp.b` matched all 2048 bytes; page CRC32 `0x81810323`; script CRC32 `0x8f4aa3a8`; `iminfo` legacy header/data checksum OK |
| Expected boot image CRC32 | `0x8f4aa3a8` over the 639-byte `boot.scr` |
| Backup | two-block raw+OOB segment above, plus a fresh guarded read before any write |

No erase, raw OOB input, `saveenv`, or environment write occurred. The write used
the standard U-Boot NAND path and U-Boot's own NAND ECC behavior. This validates
this boot-script write/read path only; it does not establish that future Linux
NAND writes use the same ECC format.

Commands recorded in the UART evidence:

```text
iminfo 0x08000000
crc32 0x08000000 0x27f
nand read 0x08100000 0x009c0000 0x800
mw.b 0x08200000 0xff 0x800
cmp.b 0x08200000 0x08100000 0x800
nand write 0x08000000 0x009c0000 0x800
nand read 0x08100000 0x009c0000 0x800
cmp.b 0x08000000 0x08100000 0x800
crc32 0x08100000 0x800
crc32 0x08100000 0x27f
iminfo 0x08100000
```

## Stage 10 diagnostic evidence (2026-11-07)

- The reset/U-Boot UART capture reached `Zynq>` with autoboot interrupted. It
  reported NAND boot, NAND initialization, and bad-CRC environment fallback;
  no BBT scan/repair/write text appeared in the captured startup.
- The Stage 8 guarded FIT SHA256 was
  `76ce997326a500656c88609ca357cf3e6bf11c9618711f0377c4d05eabd6248f`.
  U-Boot `iminfo` validated all three embedded SHA256 hashes before `bootm`.
- Guarded Linux reports 1 GiB memory, both Cortex-A9 cores, UART, and GEM0.
  Ethernet link is 1 Gbit/s. DHCP returned no lease. The initramfs has RAM root;
  neither SD nor NAND is mounted as `/`.
- Live NAND geometry: 256 MiB, 2048+64-byte page, 128 KiB eraseblock. MTD
  partitions: mtd0 `0x02000000` bytes, mtd1 `0x0df20000` bytes. Both report
  `flags=0x0000`, `Device is writable: false`. `mtd-ro-audit` returned 256 good
  and 0 marker-bad for mtd0; 1785 good and 0 marker-bad for mtd1. These Linux
  marker results are not an authoritative reconciliation of historical BBT
  formats and do not cover the final seven physical blocks.
- Runtime Linux ECC reports strength 4, step 512. The fresh boot-script window
  read completed with no increase from zero `mtd0/ecc_failures`. The DT and
  pinned Micron driver select on-die ECC. Linux BBT creation/scan is suppressed
  by the guarded driver; no BBT scan messages appeared in the diagnostic boot
  or `dmesg` capture.
- UART derived the presented SSH key fingerprint as
  `SHA256:1ov50XlLw+PbYMCwEa5jwBfUwvBuoLwHiktwXezXAUE`, matching SSH's changed
  key prompt. DHCP did not assign an IPv4 address, so checks continued over UART.

UART records and SHA256 values:

| Log | SHA256 |
|---|---|
| `logs/stage10-reboot-to-uboot.bin` | `e6ba53219f9b4d3b7a5dfec4b58daa5cee067d3223af85b1a2afbd8643d16a4f` |
| `logs/stage10-guarded-fit-ymodem.bin` | `15f32d3516c7d84b2a57f9f90fc44c8a3b7e81dbf22e5c33bdd52b9a32718b77` |
| `logs/stage10-fit-iminfo.bin` | `5de76c2d40be0e55ecb4cca0ce91322523fa98eb9da8f1344a2b272687d8fc04` |
| `logs/stage10-guarded-bootm.bin` | `f9086065fe5d3fed5a1b38b418152c244bd6742b2a142b907d04eec60fa8adb9` |
| `logs/stage10-runtime-audit.bin` | `11d3f736d36c1b9eccb9192d20e99fc2b4843bf2395cd725c859cc80bd1d3677` |
| `logs/stage10-mtd-guarded-audit.bin` | `d90c2d108109bd5e14a804baeb8537277822ad35c6f852879c9caa2ceebe3a9e` |
| `logs/stage10-script-slot-current-read.bin` | `aa8d3e4d4771e6dc76a4e6a3d8d2430a949df024a7898f57e449563fe8de2f86` |

The fresh main-area read SHA256 was
`3b874d3ba46c638fc3094f8e92fb744ca974893873f8885f54e23760f9b6311b`; 0 bytes
were non-`0xff` and the ECC failure counter remained 0.

The current backup copy of blocks 78–79 was compared with the corresponding
270336-byte raw+OOB range in both full captures. Both match byte-for-byte and
both have SHA256 `58ad071bac15fc149fc3e57e01d42e74f1fb6edabd5d0c80cfbc453b1a594bbf`;
all main and OOB bytes are `0xff`. All files in
`backups/2026-11-04/SHA256SUMS` pass their manifest. `/dev/ttyUSB0` is present;
the Stage 10 UART capture shows Ctrl-C reached the U-Boot prompt, and the
following capture reached the guarded Linux root shell. No other process had
UART open at the check.

## Automatic NAND boot result

After the readback checks, `source 0x08100000` was run once to validate the
script commands. It attached UBI, loaded the kernel and DTB, and Linux mounted
`ubi0:rootfs` as `/`. Then the NAND-root system was rebooted with autoboot left
uninterrupted. U-Boot used its default environment and executed the standard
NAND script hook:

```text
NAND read: device 0 offset 0x9c0000, size 0x40000
NAND: Trying to boot script at 3000000
## Executing script at 03000000
```

The automatic script attached UBI, loaded `/boot/zImage` and
`/boot/websdr.dtb`, and booted Buildroot. UART and SSH checks after this
uninterrupted boot confirmed:

- `root=ubi0:rootfs`, root mount `ubi0:rootfs / ubifs rw`; no SD mount.
- Linux 5.15.36 Buildroot; CPUs `0-1`; `MemTotal=1026248 kB`.
- Ethernet `eth0` UP at `192.168.1.53/24`; SSH key login works.
- `/etc/stage9-nand-persistence` SHA256 remains
  `14de2747981f5c5b93a6e9ad91643248271f13256417968c196552681d603a75`.

The SD was inserted for this test. The separate cold-start test below confirms
the same path with the card physically removed.

New operation logs:

| Log | SHA256 |
|---|---|
| `logs/stage10-console-reboot-to-uboot.bin` | `b5eb18808f4c6fbffeb19b8673a6d5c271ae86a6823437aa07ee306cc036479c` |
| `logs/stage10-boot-page-ymodem.bin` | `cf062d70c9b66e656763ed192d68e91d4de6e62098e0fdee6a2bc35c0c2d5ed5` |
| `logs/stage10-page-prewrite-verify.bin` | `6f2baa1e798b53c2afcc4df3c1a6e275adca9d94778d6ab7cc4ffe200509bde5` |
| `logs/stage10-boot-page-write.bin` | `fd9d5b8821b9f0e314eed6c3f12fe353c6dd3a12b7cf244704865bcecedec7e4` |
| `logs/stage10-boot-page-readback.bin` | `52be549fef64cae14e4ac696514e31a67b28ea4d388c7a6086e4cac9c15f6687` |
| `logs/stage10-manual-script-boot.bin` | `8421dea998dfe79494a9bee92150b5775367f73b19d1186c89a4d40adb9d367f` |
| `logs/stage10-autoboot-attempt.bin` | `06ff28d12bf1f2d1539199bee5886e73a7d3c8209d69ee21f2106378df2e4f70` |
| `logs/stage10-autoboot-runtime-check.bin` | `f894d0a8f0c4c5c9f18cfe2bdc933d9e46dbf22a01da1494333b576c3c25149e` |

## Cold start with SD removed (2026-11-07)

The user physically removed the SD card and cold-powered the board. UART showed
NAND boot, the U-Boot NAND script hook, UBI attach, kernel/DTB load from UBIFS,
and successful Buildroot startup. The SD was absent for this cold-start test.
After power loss UBIFS reported `recovery needed` and `recovery completed`, then
mounted `ubi0:rootfs`; no filesystem on MMC was mounted.

SSH from the host succeeded at `192.168.1.53` using the existing NAND-root host
key. Runtime checks confirmed `ubi0:rootfs / ubifs rw`, CPUs `0-1`,
`MemTotal=1026248 kB`, Ethernet UP, `mtd1/ecc_failures=0`, and the persistent
file SHA256 still `14de2747981f5c5b93a6e9ad91643248271f13256417968c196552681d603a75`.

Cold-boot UART log:

```text
logs/stage10-cold-boot-no-sd-uart.bin
SHA256 15870f69f80f63e2da18239710cd3df11d9e4f40373bd7dda2f30a0895e2752e
```

This completes the Stage 10 no-SD boot criterion.

## Status

Automatic Buildroot boot from NAND is verified both with and without the SD.
The bootloader binary and saved environment were not changed. The only NAND
change was the one-page script write recorded above.
