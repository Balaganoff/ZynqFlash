# Stage 17 — hardware SDR and DHCP status

Date: 2026-11-10
Branch: `stage17-hardware-sdr`
Writable target: experimental Antminer S9 XC7010 V1.3. V1.2 was not contacted or modified.

## Current result

The V1.3 now runs DHCP by default from persistent `/data` configuration. It acquired `192.168.1.58/24`, gateway `192.168.1.1`, and DNS servers; SSH and WebSDR HTTP work. DHCP → static → DHCP and a warm reboot were physically verified. The board returned on DHCP after reboot, with the configured hostname `zynqflash`, gateway, DNS, and `udhcpc` restored. The router's lease table was not available to this environment, so that UI check is unverified. A cold power cycle remains owner-operated.

WebSDR remains available in the explicitly selected diagnostic `test` mode. No automatic fallback is enabled. Hardware RX is not confirmed: the FPGA Manager says `operating`, and the safe driver now binds, creates `/dev/sdrdma`, and registers the original three IRQs, but the IRQ/frame counters remain zero. No IQ or RF reception is claimed.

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

- Full local Python suite: 89 tests passed after keeping the source and packaged V1.3 profile copies synchronized.
- Stage 17 + DHCP focused suite: 14 tests passed.
- Safe kernel module built against the exact V1.3 kernel output; module accepted by the running kernel.
- `RX_READ` / `WF_READ` / `RX_START` ARM ABI probe: passed as described above.
- V1.3 warm reboot: DHCP `.58`, SSH, safe module autoload, and WebSDR HTTP passed.
- Rebuilt V1.3 SDR firmware package passed manifest/hash verification and included the expected kernel module, startup services, hostname and Device Tree phandle; this package was not flashed.
- V1.3 WebSDR test source remains explicitly selected. Hardware source is not represented as tested.
- GitHub Actions run 98 passed on Python 3.10 and 3.12, including Stage 17, DHCP, CLI and installed-resource checks.

## Status by evidence level

| State | Result |
|---|---|
| Implemented | Safe read-only ABI module, V1.3 build integration, diagnostics, DHCP/static CLI, rollback service, DHCP defaults |
| Verified in software | Python tests, module/package build, profile and source-mode checks |
| Verified physically on V1.3 | Driver bind and device node, ioctl no-data/error ABI, IRQ registration, DHCP/static transitions, warm reboot, SSH, HTTP, test mode |
| Not verified | Active IQ frames/interrupts, original active bitstream ID, external SDR ADC and clocking, known-signal receive, router lease UI, cold power cycle, rootfs-update network persistence |

No boot-chain, NAND layout, BBT, FSBL, U-Boot, FPGA contents, or V1.2 state was changed in this work. V1.3 rootfs received only the safe module/init service and persistent network service/configuration.
