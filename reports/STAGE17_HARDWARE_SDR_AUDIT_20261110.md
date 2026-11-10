# Stage 17 — original eRadioSDR hardware IQ path audit

Date: 2026-11-10
Branch: `stage17-hardware-sdr`
Target: experimental Antminer S9 XC7010 V1.3, `192.168.1.55`. V1.2 was not modified.

## Result

The currently running WebSDR is using its synthetic test source. The V1.3 FPGA Manager reports `operating`, but the original `openzynqsdr` platform driver is not bound, `/dev/sdrdma` is absent, no SDR IRQ activity was observed, and no IQ transfer or RF reception is confirmed. FPGA Manager's `operating` state does not expose the active bitstream identity and is not proof that the original receive design is loaded.

Stage 17 adds read-only diagnosis (`zynqflash sdr diagnose`) and changes the Buildroot WebSDR service policy so hardware is the default and missing FPGA/driver/IQ interfaces cause a specific wait/error instead of synthetic fallback. The synthetic source becomes an explicit build option and must also be explicitly selected at runtime. The updated init service was installed on V1.3, the mode was set to `hardware`, and the service was restarted. The service now logs `waiting for real IQ path: openzynqsdr platform driver is not bound`; the synthetic WebSDR process is stopped, HTTP is unavailable, and SSH remains available. The previous service script was retained at `/data/maintenance/S98websdr.pre-stage17` and copied to the local ignored Stage17 build area before replacement. Since the current WebSDR binary was directly observed running its synthetic source before this change, an explicit test-source marker was installed so an owner can deliberately restore the diagnostic UI with `zynqflash sdr mode --target 192.168.1.55 --mode test --apply`; this does not select test mode automatically.

## Original implementation evidence

Available original artifacts were inspected from the workspace's extracted eRadioSDR image and application source:

| Artifact | Finding |
|---|---|
| Original `BOOT.BIN` | BootGen image contains FSBL, a PL partition, U-Boot and DTB. The PL partition is about 2.08 MB. |
| Separate `design_1_wrapper.bit` | Header identifies XC7Z010, Vivado 2022.2. This is a separate artifact and is not byte-identical to the PL partition in the original `BOOT.BIN`; it cannot be assumed to be the image used by that boot chain. |
| `sdrdma_main.c` and `zynq/ioctl.h` | Historical driver exposes `/dev/sdrdma` and the WebSDR RX ioctl ABI. It services PL IRQs and copies from fixed PL-to-DDR windows; it does not use Linux DMAengine, Linux DMA mapping APIs, or descriptor-based DMA. |
| Original Device Tree | `openzynqsdr` node and a 2 MiB `no-map` reserved-memory window at `0x1f400000`; the documented receive IRQs correspond to GIC hardware IRQs 61–63. |
| Original WebSDR `peri.cpp` | Uses `/dev/sdrdma`, `/dev/spidev0.0` and GPIO MIO 28/29/30. Its `fpga_start_rx` implementation is a stub/commented path, so application presence alone does not prove FPGA RX setup. |

The historical `sdrdma` source has unsafe state initialization, user-copy handling and teardown behavior (details in `reports/SDRDMA_RESEARCH.md`). It was not loaded on V1.3. The safer, read-only Stage 5 stream module was instead built against the exact running kernel and used only as a reversible diagnostic.

## V1.3 checks and reversible physical trials

Read-only live inventory before/after trials:

- Kernel: `5.15.36-xilinx-v2022.2-dirty`.
- FPGA Manager: `Xilinx Zynq FPGA Manager`, state `operating`; bitstream identity is unavailable through the exposed interface.
- Original Device Tree node: present; reserved region at `0x1f400000`, length 2 MiB.
- `/dev/spidev0.0`: present.
- Original platform driver: unbound; `/dev/sdrdma`: absent.
- PL330 is present in the SoC, but this is not evidence of the original IQ path; the historical driver copies from its PL buffer windows.
- Interrupt lines 61–63 showed no SDR activity.
- `/data`-backed runtime source configuration was absent during the observed legacy session; the legacy init script explicitly set `WEBSDR_TEST_SOURCE=1`.
- Stage 16 NAND map and `/data` remained intact; no NAND, SD, BBT, FSBL, U-Boot or environment writes were made in these tests.

Trials:

1. Built the Stage 5 read-only diagnostic module with the target's exact kernel build output and matching vermagic. It bound to `openzynqsdr`, mapped the reserved region and created its diagnostic device. IRQ/frame/drop/unstable counters remained zero over the observation interval. It was unloaded afterward.
2. Loaded the original `BOOT.BIN` PL partition temporarily through FPGA Manager, then repeated the IRQ observation: no SDR IRQs or frames.
3. Loaded the separate `design_1_wrapper.bit` after conversion to FPGA Manager PCAP format, then repeated the observation: no SDR IRQs or frames.
4. Restored the PCAP payload extracted from the current V1.3 NAND boot image, confirmed FPGA Manager state `operating`, unloaded the diagnostic module and removed temporary artifacts from `/lib/firmware` and `/tmp`.

These tests establish that the Manager accepted the candidate images and that the diagnostic kernel binding worked. They do **not** establish which design was active by ID, that an ADC is physically absent, that IQ samples were produced, or that RF reception works. External ADC presence and clocking remain unconfirmed. No signal-source/loopback test was possible.

## Changes in this branch

- Added read-only `python3 zynqflash.py sdr diagnose --target ...` with distinct reporting for software presence, FPGA Manager state, original driver/device, IRQ activity, IQ transfer evidence and RF confirmation.
- Added an explicit source-mode command: `zynqflash sdr mode --target ... --mode hardware|test`; applying a mode is explicit, persisted under `/data/config/zynqflash/sdr-source`, and test mode is refused unless compiled into the firmware.
- Buildroot now defaults the optional synthetic-source compile flag to off. Selecting `websdr-test-source` compiles it and installs an explicit marker.
- Updated `S98websdr`: absent mode means hardware; hardware waits on clear FPGA/DT/driver/device checks and never sets the synthetic-source environment variable. Test mode requires both the explicit persistent selection and build marker.
- Added offline tests and CI invocation for Stage 17 on Python 3.10 and 3.12.

## Verification

- `test_zynqflash.py`: 16 passed.
- `test_stage14.py`: 13 passed.
- `test_stage15.py`: 10 passed.
- `test_stage16.py`: 23 passed.
- `test_stage17.py`: 4 passed.
- `sh -n buildroot/external/package/websdr/S98websdr`: passed.
- `git diff --check`: passed.
- Live diagnostic command on V1.3: correctly reported software present, FPGA Manager operating, original driver absent, no IRQ activity, IQ not confirmed, RF not confirmed.
- Live runtime check after service update: SSH available; WebSDR process absent; HTTP unavailable by design while required hardware driver is missing; service log reports the precise blocker; test-source process is not running.

## Remaining hardware work

The actual original IQ path is not ready on V1.3. To continue beyond the diagnostic boundary, determine the matching original FPGA image/ADC clock and physical ADC wiring, replace or repair the unsafe historical driver with an ABI-compatible safe implementation, then demonstrate nonzero IQ frames and test WebSDR against a known RF/IQ input. Do not label the receiver as hardware-ready or RF-verified before those steps pass.
