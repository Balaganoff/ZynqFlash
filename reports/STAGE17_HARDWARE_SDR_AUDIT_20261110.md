# Stage 17 — hardware SDR and DHCP status

## v0911 NAND integration and installation

The hardware-only V1.3 package was built from pinned sources and the
locally imported v0911 BIT. It programs the fabric from NAND before
loading SDRDMA and prepares the WebSDR clock profile at 61.44 MHz.
The Device Tree sets the PS FCLK1 reference to 62.5 MHz.

The verified package was installed via the TFTP/UART RAM environment.
MTD reported zero bad blocks and zero uncorrectable ECC failures. The
installer retained a whole-NAND local backup, updated the rootfs volume
in place, verified hashes for 56 files in `/data`, and verified readback
of rootfs, kernel and DTB. The installed image booted without SD
(`BOOT_MODE=4`), loaded v0911 through FPGA Manager and bound SDRDMA.
The FSBL, U-Boot and boot-integrated PL image were preserved.

In a UART-started NAND boot using the installed kernel, DTB and UBIFS,
the driver reported 4,575 captured RX frames. No waterfall frames were
observed and WebSDR repeatedly exited with signal 11 before serving
streams. Audio and waterfall from NAND remain pending. On the next
UART inspection the board was running the Ubuntu SD image again, so
the failing NAND process was unavailable for crash capture.

## eRadioSDR v0911 audit (2026-11-24)

The local `Antminer_eradiosdr_v0911(1).rar` passed UnRAR extraction. Its SHA256 is
`3cd0dcd4b2eb91d72b23a2b107bb9234d40a260d6b273a21f8de73ba91fc629e`.
The 7,994,343,424-byte image was inspected through read-only loop devices.
The SHA256 values for `BOOT.BIN`, `design_1_wrapper.bit`, `image.ub`,
`boot.scr` and `uEnv.txt` all match the v0711 values below. The previous
temporary V1.3 trial therefore already exercised the exact standalone PL bits
that v0911's U-Boot script loads. It yielded zero IRQ and frame activity with
the tested Linux setup.

v0911 ships `sdr/bin/websdr.bin` on the FAT partition (SHA256
`caf967c3564ab5c3f2b51f9f121bd4ae6735619957f2b766419cb5bc682061bc`).
It is ARM hard-float and requires symbols through GLIBC_2.38. Its
`fpga_start_rx()` symbol consists of a single Thumb `bx lr` instruction, so
the v0911 executable also leaves that call as a no-op. The archived executable
and its configuration stay local. The NAND build still uses the pinned
Buildroot application source and the safe driver.

### Live v0911 SD reference on the experimental bench

Strict SSH to `192.168.2.28` reached Ubuntu `WebSdr` with kernel
`5.15.36-xilinx-v2022.2`. The read-only SLCR boot-mode check returned
`0x5` (SD), root was `/dev/mmcblk0p2` (ext4), and `/proc/mtd` listed no
devices. `MemTotal` was 506,416 KiB. The DT identifies a generic Zynq-7000,
so the board revision still needs confirmation when switching to NAND.
The live executable, SD BIT and FIT hashes match the audited v0911 artifacts.
The running application has open descriptors for `/dev/sdrdma`,
`/dev/spidev0.0` and `/dev/gpiochip0`.

The vendor driver v11 counted 180 new GIC 61 (RX) and 70 new GIC 62
(waterfall) interrupts over three seconds. GIC 63 did not increment in
that window. The FPGA Manager reported `operating`. This establishes live
PL interrupt activity in the SD stack. The owner confirmed that this same
V1.3 assembly follows the eRadioSDR pinout and produces working waterfall
and audio when booted from the v0911 SD image. The ADC is clocked from the
PL in this assembly. A controlled known-signal measurement has not been
recorded.

The SD kernel has `clk_ignore_unused earlycon`, and its active FCLK1 is
62.500 MHz, compared with the earlier NAND observation of about 100 MHz.
Both DTs use `fclk-enable = <2>`. The firmware builder was dropping the
SDR DTS clock policy when it rewrote `/chosen/bootargs`. SDR packaging now
keeps `clk_ignore_unused earlycon` in both the generated DTB and generated
UBIFS boot script. The policy leaves rate selection to the clock setup.
The required rate for the NAND PL combination still needs verification.
The SD reference was inspected with read-only commands.

### NAND comparison on the same V1.3 without SD

The Pico UART enumerated as COM3 and showed the V1.3 ZynqFlash banner.
The NAND boot returned SLCR boot mode `0x4`, root `ubi0:rootfs` (UBIFS),
no MMC device, DHCP address `192.168.2.35` and the recorded NAND MAC.
MTD reported 128 KiB eraseblocks and zero root MTD ECC failures. FCLK1 was
enabled at 99,999,999 Hz. The installed kernel command line lacks
`clk_ignore_unused` and the builder change has yet to be tested on this boot.
The owner confirmed that this bench uses an ADC clock generated inside the
PL. The PS FCLK1 readings are therefore recorded separately from the ADC
sampling frequency. The NAND WebSDR startup log's `ADC_CLOCK: 40.000000 MHz`
is an application value and was not measured at the ADC.

A 12-second hardware-mode WebSDR trial used a volatile source file and the
existing NAND fabric. RX and both waterfall IRQ/frame counts stayed at zero.
The trial did not program the fabric or change clocks, boot slots, NAND
volumes or the persistent SDR source selection.
After the temporary trial, WebSDR was slow to respond following service
restart. A UART warm reboot returned to the same DHCP address and restored
HTTP 200 in the explicitly selected synthetic test mode.

The local OpenZynqSDR_HW source tree documents an external AD9226 board.
Its XDC maps the 12 ADC bus signals and puts `adc_clk` on Y17. The source
constraints are a lead for a reproducible hardware build. Their relationship
to the vendor bitstream and the wiring and clock on the physical V1.3 still
need verification.

`sdr diagnose` now reports the one-second changes in the RX and both waterfall
frame counters alongside the cumulative values. A zero delta means the driver
captured no new frames in that interval. A missing or decreasing counter gives
`null`. This allows the next V1.3 trial to distinguish current activity from
frames captured earlier in the driver's lifetime. The final test still needs a
known RF signal, followed by NAND boot and receive verification without SD.
The workstation had no SSH response from either historical V1.3 address and
no matching FT232R UART during this audit. No board storage was written.

## Earlier physical audit

Date: 2026-11-10
Branch: `stage17-hardware-sdr`
Writable target: experimental Antminer S9 XC7010 V1.3. V1.2 was not contacted or modified.

## Current result

The V1.3 now runs DHCP by default from persistent `/data` configuration. It acquired `192.168.1.58/24`, gateway `192.168.1.1`, and DNS servers; SSH and WebSDR HTTP work. DHCP → static → DHCP and a warm reboot were physically verified. The board returned on DHCP after reboot, with the configured hostname `zynqflash`, gateway, DNS, and `udhcpc` restored. The router's lease table was not available to this environment, so that UI check is unverified. A cold power cycle remains owner-operated.

WebSDR remains available in the explicitly selected diagnostic `test` mode. No automatic fallback is enabled. Hardware RX is not confirmed: the FPGA Manager says `operating`, and the safe driver now binds, creates `/dev/sdrdma`, and registers the original three IRQs, but the IRQ/frame counters remain zero. No IQ or RF reception is claimed.

### Trusted SSH recovery and v0711 temporary trial

The current board was positively identified on `192.168.1.58`: its observed MAC was `00:0a:35:00:01:22`, UART printed the V1.3 Buildroot identity, and HTTP on port 8073 responded. The SSH host key was read directly from the V1.3 Dropbear files over the serial console and matched the key offered by SSH; strict host-key checking stayed enabled. The old known-host entry belonged to the earlier Ubuntu/SD environment, while the NAND Buildroot Dropbear generated a different host identity. Separately, `/root/.ssh/authorized_keys` lacked the workstation's current key. Both causes were corrected without reflashing: the old host pin was replaced only after the UART comparison, and the existing authorized key set was preserved while adding the workstation key. A startup service now persists Dropbear host keys and authorized keys under `/data/config/zynqflash/ssh`; after a warm reboot, strict SSH authentication and the same host identity succeeded.

For the v0711 test, the original PL restore image was staged in RAM and its SHA256 checked. WebSDR and `sdrdma_safe` were stopped and checked inactive before loading the exact extracted standalone `design_1_wrapper.bit` conversion through FPGA Manager. The write returned success and manager state became `operating`. The safe driver was rebound; the device and IRQ mappings came up, but IRQ counters, IQ frames and waterfall frames remained zero. No SPI/GPIO RX command or guessed register write was issued. The original saved PL payload was then loaded through FPGA Manager, the safe driver and WebSDR were restarted, and `/` and `/admin` returned HTTP 200 in explicit `test` mode. Temporary candidate and restore files were removed from RAM. A subsequent warm reboot confirmed the recovered PL/driver state, SSH, DHCP `.58`, mounted writable `/data`, and WebSDR. This was a volatile FPGA Manager experiment only: no experimental bitstream was written to NAND or SD.

## Original eRadioSDR findings

- The extracted original `BOOT.BIN` contains FSBL, a PL partition of about 2.08 MB, U-Boot, and a DTB. A separate `design_1_wrapper.bit` identifies XC7Z010 / Vivado 2022.2, but is not the same payload as the `BOOT.BIN` PL partition. Neither image could be identified as the currently active fabric design by the target's FPGA Manager interface.
- The original Device Tree describes `openzynqsdr`, a 2 MiB `no-map` PL-owned DDR region at `0x1f400000`, and GIC hardware IRQs 61–63. The Linux allocator assigned virtual IRQs 53–55 on V1.3; the safe module maps these to GIC 61–63, all currently at zero counts.
- The historical `sdrdma` copies PL-owned buffers from reserved DDR. It does not use Linux DMAengine or descriptor-based DMA. The sound read is 12,800 bytes and waterfall reads are 32,768 bytes per channel. Original `RX_READ` and `WF_READ` use packed 32-bit userspace destination pointers; WebSDR invokes those read ioctls. It configures the radio through SPI and GPIO. Its `fpga_start_rx()` has the `RX_START` ioctl commented out, and the original application does not invoke a known RX-start register sequence. No undocumented PL register write was guessed.
- Linux reports one IIO device named `xadc`, which is the Zynq PS monitor and does not establish the presence of an external SDR sampling ADC. The diagnostic temporarily mounts debugfs to read the clock summary, then unmounts it. It reports PS-to-PL FCLK0 50 MHz disabled, FCLK1 99.999999 MHz enabled, FCLK2 33.333333 MHz disabled, and FCLK3 50 MHz disabled. The route from FCLK1 to SDR logic and any external ADC sample clock are not identified; ADC wiring and sample-clock status remain unverified.
- The original kernel driver has unsafe user-pointer, bounds, state and teardown behavior (see the previously checked source). It is not loaded. There is no evidence that missing IRQs alone mean a bad bitstream: RX activation, sample clock, external ADC and the precise PL image all remain possible dependencies.

## Safe driver implementation and physical check

`sdrdma_safe` is a read-only driver for the original application's `RX_READ` / `WF_READ` ABI. It binds through `openzynqsdr`, maps only the declared reserved-memory window, copies samples to userspace with checked `copy_to_user`, queues bounded frames, handles the three threaded IRQs, and reports counters. It does not write PL registers or arbitrary physical memory. `RX_START` returns `EOPNOTSUPP`; this is deliberate until the original activation contract is established.

The module was compiled against the V1.3 kernel build tree (`5.15.36-xilinx-v2022.2-dirty`), installed in the experimental rootfs, and loaded by an init service. Physical checks confirmed:

- driver bound to `openzynqsdr`; `/dev/sdrdma` exists;
- IRQ mappings are GIC 61, 62, 63 (Linux virtual IRQs 53, 54, 55);
- ARM userspace ABI probe: `RX_READ` and `WF_READ` return the original no-data result `11` with their expected lengths; `RX_START` returns `EOPNOTSUPP` (errno 95);
- after warm reboot, DHCP, driver autoload, SSH and HTTP returned;
- current counters: all three IRQs 0, captured sound frames 0, captured WF frames 0.
- explicitly selected hardware mode with the bound module: WebSDR started without the synthetic-source environment variable, but no IRQ/frame appeared. Test mode was restored explicitly and HTTP returned to 200.

The full SDR package builder now compiles and includes the module and init service for the V1.3 profile. A local reuse-build produced and verified a firmware package without rewriting the board. The generated package contains the `openzynqsdr` reserved-memory phandle, matching IRQ names, module in the exact kernel-release directory, `S96sdrdma-safe`, DHCP startup service, hostname and DHCP interface defaults. V1.3 package construction passed. The V1.2 profile intentionally has no qualified matching kernel build output for this module yet; no V1.2 operation was performed.

These results establish safe driver binding and ABI behavior, not active DMA traffic, real IQ, ADC presence, or RF reception. The supported transfer model is FPGA-written reserved DDR plus interrupts, as described by the original driver, not Linux DMAengine.

## DHCP and network configuration

New Buildroot images use BusyBox `udhcpc`, DHCP Ethernet, and hostname `zynqflash`. A persistent `/data/config/zynqflash/network.conf` supports DHCP or static IPv4; `/data` survives rootfs replacement by the existing installer policy. The CLI provides `network show`, `check`, `set`, `confirm`, and `rollback`; the interactive menu includes network setup. Applying a change requires the known UART character device to be present, snapshots the previous config, arms an on-device timed rollback before restarting Ethernet, and confirms only after reconnecting to the same MAC and pinned SSH key. Static changes are constrained to the currently reachable subnet. SSH is not disabled.

Physical V1.3 transitions were made at the same DHCP lease address, first from the former `.55` static address to DHCP `.58`, to static `.58`, and back to DHCP `.58`. DHCP returned gateway/DNS and kept `udhcpc` active; static mode removed `udhcpc` and retained its requested route/DNS. The warm reboot restored DHCP and HTTP. Network config survived that reboot. Firmware-update persistence follows the separate `/data` volume design; a rootfs update was not performed during this network test.

Example:

```sh
python3 zynqflash.py network show --target 192.168.1.58
python3 zynqflash.py network check --target 192.168.1.58
python3 zynqflash.py network set --target 192.168.1.58 --mode dhcp --apply
python3 zynqflash.py sdr diagnose --target 192.168.1.58 --profile antminer-s9-xc7010-v1.3
```

## Verification

- Full local Python suite: 92 tests passed after the v0711 and persistent SSH-key tests were added.
- Stage 17 + DHCP focused suite: 14 tests passed.
- Safe kernel module built against the exact V1.3 kernel output; module accepted by the running kernel.
- `RX_READ` / `WF_READ` / `RX_START` ARM ABI probe: passed as described above.
- V1.3 warm reboot: DHCP `.58`, SSH, safe module autoload, and WebSDR HTTP passed.
- Rebuilt V1.3 SDR firmware package passed manifest/hash verification and included the expected kernel module, startup services, hostname and Device Tree phandle; this package was not flashed.
- V1.3 WebSDR test source remains explicitly selected. Hardware source is not represented as tested.
- GitHub Actions run 98 passed on Python 3.10 and 3.12, including Stage 17, DHCP, CLI and installed-resource checks.
- GitHub Actions run 112 passed on Python 3.10 and 3.12 after the v0711 profile, overlay, and test were added; the new SSH persistence changes require a fresh CI run.

## Status by evidence level

| State | Result |
|---|---|
| Implemented | Safe read-only ABI module, V1.3 build integration, diagnostics, DHCP/static CLI, rollback service, DHCP defaults |
| Verified in software | Python tests, module/package build, profile and source-mode checks |
| Verified physically on V1.3 | UART-authenticated SSH host identity and key login, persistent SSH keys across warm reboot, temporary v0711 FPGA Manager load and PL restore, driver bind and device node, ioctl no-data/error ABI, IRQ registration, DHCP/static transitions, DHCP reboot, `/data`, HTTP root/admin, explicit test mode |
| Not verified | Active IQ frames/interrupts, original active bitstream ID, external SDR ADC and clocking, known-signal receive, router lease UI, cold power cycle, rootfs-update network persistence |

No NAND layout, BBT, FSBL, U-Boot, environment, SD, or V1.2 state was changed in this work. FPGA fabric was temporarily reconfigured for the v0711 test and then restored from the verified saved PL payload; it was not persisted. V1.3 UBIFS/rootfs received the safe module/init service, persistent network service/configuration, and persistent SSH key service/links. `/data` also received the authorized-key set and persistent Dropbear host keys; no secret material was copied into the repository.

## Original eRadioSDR v0711 package audit

The exact requested archive was downloaded from `https://espradio.ru/eradiosdr/Antminer_eradiosdr_v0711.rar` (HTTP ETag `"8667d373-65fa21e290235"`), verified with `unrar t` (`All OK`), and extracted locally. Archive SHA256 is `c186b04efec0f8803432effea2b40b8d44946508bdaae5ca6c482e9ad70a267c`; its only member is a 7,994,343,424-byte raw disk image (SHA256 `18842eb7d68f8242bf6498739d8a0da818974287dd6869f28c9410a8b7ea6e30`). The image has a 100 MiB FAT boot partition and a 7.3 GiB ext4 root partition. Extracted boot files are kept in the ignored local `build/stage17-v0711/` workspace, not committed or uploaded.

Extracted artifacts and hashes:

| Artifact | Size | SHA256 |
|---|---:|---|
| `design_1_wrapper.bit` | 2,083,852 B | `559ce4cf4ead1ab4ef3eb51d385d1737af0d5c3e9b7f237b2ab7c5cfb7797436` |
| `BOOT.BIN` | 3,157,336 B | `7b07d3b6cad1e5644debfcad2142e97dfd94fbb3560e32add1c9d4979dbaeb75` |
| `image.ub` | 4,615,116 B | `7894c6bd36f4b7dec0a67bfd0bba0b1827eed00fbfb4e7f7b4b0994d8303a40e` |
| FIT `system-top.dtb` | 18,966 B | `24c38d4fa4ab8e90b84bdda876d9fc01ddd3ab0624a5586e74a2bbc91b54149c` |
| FPGA Manager conversion of standalone BIT | 2,083,692 B | `368d260fae42fb0055f3e5e104f4e76e40a2d444531bcc46b90c0f8d0fb2abab` |

The BIT header identifies part `7z010clg400` (XC7Z010), Vivado 2022.2, date 2026-11-05. The conversion method was validated against the earlier original standalone BIT: reverse bytes in each 32-bit word, then remove the 48-byte preamble before sync word `66 55 99 aa`; the known artifact reproduced byte-for-byte. The v0711 converted candidate is dword-aligned and has the required sync word.

The archive's `BOOT.BIN` has a separate 2,083,744-byte PL partition (SHA256 `0b5ab450f950980e2df557eba024723ae5080c3d3bb0fdded8bce6e36cf8eb4d`). After the same sync offset, it differs from the standalone v0711 BIT at byte offset 249,936; 453,993 bytes differ in the compared payload. The boot script explicitly loads `design_1_wrapper.bit` with U-Boot `fpga loadb` before `bootm image.ub`, so the two packaged images are intentionally both in the SD boot path, but their implementation identity and compatibility with the current NAND PL are not established. This difference is a qualification blocker, not a reason to substitute one artifact for the other.

Against the earlier standalone FPGA Manager image (`8792e29b…`), v0711 first differs at byte 249,972 and has 447,934 differing bytes. Against the saved current-NAND PL payload (`fd233fc…`), it first differs at byte 249,105 and has 566,643 differing bytes. The v0711 BOOT.BIN PL partition hash exactly matches the previously audited historical BootGen candidate (`0b5ab450…`); the newly dated standalone `.bit` is a distinct implementation. No bitstream was selected based only on its filename or package association.

The FIT and BOOT.BIN Device Trees contain byte-identical FDT data (the BootGen partition has two trailing zero pad bytes). Both describe `openzynqsdr` with IRQ tuples `<0 29 1>`, `<0 30 1>`, and `<0 31 1>` (GIC hwirqs 61–63), and a 2 MiB no-map region at `0x1f400000`. The v0711 `openzynqsdr` node does not reference that region with `memory-region`; the current V1.3 Buildroot DTS does. A small overlay at `fpga/profiles/eradiosdr-v0711-memory-region.dtso` adds the phandle reference. It compiled and applied successfully to the V1.3 Buildroot DTB, and the merged node points at phandle `0x12`.

The archived root filesystem contains an original `sdrdma.ko` built for `5.15.36-xilinx-v2022.2`, with an `openzynqsdr` OF alias. It is the vendor module, not the audited safe module, and is not loaded. `sdrdma_safe` implements the original `RX_READ` / `WF_READ` buffer ABI; its `RX_START` remains explicitly unsupported and it does not provide the original driver's GPIO control ioctls. Thus the data-read ABI is compatible, while complete application control/RX activation is not established. The original app source still has `fpga_start_rx()` stubbed/commented as documented above; no register write was inferred.

The package provides no HDL, XDC constraints, or design source that proves a 61.440 MHz clock route or AD9226 pin/interface connectivity. Its Device Tree has no AD9226 node or explicit 61.44 MHz clock declaration. The BIT metadata and matching chip part alone do not prove those electrical or PL properties. ADC presence, clocking, RX register contract, and actual samples therefore remain unverified.

### Physical test and recovery details

The UART-trusted SSH and temporary-load sequence is recorded above. The exact restore payload was `build/stage17/v13-nand-current-pl.bin` (2,083,696 B, SHA256 `fd233fcbe2fe06abb73594712587eccb073c281e5fa58d6d094a4ca809a00e57`), identified previously as the current NAND PL payload. Both candidate and restore payloads were copied to target tmpfs and hash-checked before use. The candidate was loaded only through FPGA Manager; restore completed successfully and was followed by a warm reboot. Candidate bytes were not installed in persistent firmware storage.

The archive's `boot.scr` SHA256 is `7013e14923fbe461c4ecd745214fcafcb0ffaddb10865f9135cd8624637359f4`; it imports `uEnv.txt` (SHA256 `84b220ef9b580e4eb23d318bcfce658816f0a39d9591565dcc033d72005a56df`) which explicitly loads the standalone `design_1_wrapper.bit` via U-Boot `fpga loadb` before `bootm image.ub`. This confirms the intended v0711 SD boot sequence, not that the same standalone image matches the NAND's boot-integrated PL partition. The successful runtime manager test is evidence the converted bitstream can be accepted by this XC7Z010/manager setup; it does not qualify clocks, ADC pins, RX control or live samples.

### Safe integration status

Added `eradiosdr-v0711-unqualified` as an analysis-only V1.3 profile in the FPGA catalog. It records the source and hashes but has `manager_load_allowed: false`; registration and validation remain fail-closed. Added the DT overlay for the reserved-memory binding. The v0711 firmware binary is deliberately not bundled into Buildroot or a release package until PL identity, clock/ADC wiring, the RX start contract, the driver/application ioctl coverage, and a trusted physical test are established. Tests assert that the profile cannot be dynamically loaded and that the overlay targets the safe reserved-memory binding.
