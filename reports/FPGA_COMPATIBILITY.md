# FPGA image compatibility with historical SDRDMA

## Images found

1. `research/initial-audit/extracted/mnt/fat_disk/design_1_wrapper.bit` is a
   Xilinx BIT image targeting `7z010clg400`, version string `2022.2`, build
   `2026/09/24 00:11:23`; length 2,083,852 B; SHA256
   `1cec4d4a677a7dbb5ae5f9f0910f1ad3ffcbade8c7370ee6921406a8b37bc78d`.
2. The BOOT.BIN component table saved in `research/initial-audit/boot-analysis.json`
   identifies a bitstream partition of 2,083,744 B at offset `0x1e740` in the
   SD BOOT.BIN. BootGen report names it `system.bit` and marks it as the PL
   configuration partition. The separate `.bit` file and the packaged partition
   are not byte-identical: the BIT header/padding and BootGen word encoding must
   be accounted for, and a direct comparison after word reversal still differs.
   Treat them as two candidate images until a correct inverse transformation or
   source-project build proves identity.
3. The historical original NAND BOOT backup contains an older `bm_btccv_fpga.bit`
   partition of 520,936 B (BootGen partition record from `details.txt`), unlike
   the 2,083,744 B partition in the hybrid image. These are not the same
   bitstream artifact.

## Which image did the last standard FSBL boot configure?

The two current full raw+OOB captures deinterleave to main-area bytes that match
the canonical `BOOT-HYBRID.BIN` for its complete 3,194,200 B length. The hybrid
was created from the SD BOOT.BIN while transplanting the NAND FSBL component;
it retained the SD BOOT.BIN PL partition. The actual current NAND prefix is
therefore the hybrid image at byte level. The successful physical reboot log
contains FSBL `FPGA Done !`; the BootGen table includes the PL partition. Together
these support that штатный FSBL successfully configured the PL from the hybrid
image on that boot. The current RAM Buildroot did not reconfigure the FPGA.

The offline extractor `tools/extract_bootgen_nand.py` independently deinterleaved
the first 2048 physical pages (main area only) from the raw+OOB capture and found
the 3,194,200-byte BootGen image. Its SHA256 is the canonical hybrid hash
`c7f85167c4e739b59e8b785609f502039469157a6ebebfbc9eb8ace65d2fe9a6`. Extracted
partition 1 (`system.bit`, raw BootGen-encoded payload) is 2,083,744 B with SHA256
`0b5ab450f950980e2df557eba024723ae5080c3d3bb0fdded8bce6e36cf8eb4d`. It is saved
at `build/stage5/boot-extract/partition-1.bin`; adjacent manifest lists all
partition payload hashes. This is a forensic copy, not a directly flashable `.bit`
file or an ECC-corrected NAND image.

What this does **not** prove: internal HDL version/commit, correspondence to
`design_1_wrapper.bit`, SDRDMA v11 ABI compatibility, or uninterrupted state
after boot. There is no known read-only FPGA design ID in the saved source. The
application's `fpga_signature()` is a constant stub (8 RX/2 WF), and the old
driver never implements the `GET_SIGNATURE`/`GET_DNA` ioctls declared in its
userspace header. A signature cannot be trusted/read through that API as saved.

The raw main-area equality is especially useful here: it avoids relying on the
earlier Linux PL35x host-ECC read, which falsely corrected 491 BOOT bytes because
it interpreted on-die ECC OOB as host ECC. It does not prove BootROM/FSBL runtime
feature state, only which byte image is present in the saved NAND captures.

## Compatibility conclusion

- **Confirmed experimentally/offline:** current raw+OOB dumps contain exact
  hybrid BOOT bytes; original NAND backup and hybrid carry different-sized PL
  partitions; FIT boot's FSBL reported `FPGA Done !`.
- **Confirmed by image metadata/source:** SD BOOT has a BootGen `system.bit`
  component and the standalone BIT targets Zynq-7010 `7z010clg400`; historical
  SDRDMA source expects fixed DDR buffers and 3 PL IRQs.
- **Hypothesis:** the hybrid's 2.08 MB PL image is the intended current SDR design
  used with the saved OpenZynqSDR app, because these files coexisted on the SD.
- **Not verified:** exact HDL source, identity of packaged `system.bit` with the
  standalone `.bit`, the actual configured-done state after the Buildroot FIT
  boot beyond FPGA manager `operating`, design signature/version, IRQ routing,
  sample path and SDR receive behavior.

No FPGA programming was performed during this stage. Before a later candidate
bitstream load, require either a matching source-project commit/build manifest
or a read-only logic signature verified against HDL; then compare clocks,
addresses, AXI HP connections, IQ packing and interrupt wiring. Do not infer
transmit capability from the board's transceiver label or a receiver DMA driver.

## Stage 5 candidate kernel status

A separate Xilinx `5.15.36-xilinx-v2022.2` kernel and RAM FIT have been built.
The FIT deliberately uses the exact Stage 2 DTB that previously booted on this
board, rather than the warning-producing dtc roundtrip. This supports a
controlled first kernel comparison but does not establish bitstream/driver
compatibility. The candidate has not been physically loaded, and FPGA has not
been reconfigured. FPGA identity, SDR logic version, and IRQ activity remain
unknown.

## Runtime and package-image correlation (Stage 5)

- **Confirmed experimentally:** FSBL on the physical NAND boot loaded a PL
  partition with BootGen length 2,083,744 bytes. The same byte length and SHA256
  (`0b5ab450f950980e2df557eba024723ae5080c3d3bb0fdded8bce6e36cf8eb4d`) were
  extracted from NAND's raw main-area capture and from the SD `BOOT.BIN` PL
  partition. The archived OpenZynqSDR application/driver is present on that same
  SD image. This is a strong package-level link between the active PL image and
  the historical software.
- **Confirmed physically:** FPGA manager reports `operating`; GIC hwirq 61
  (DT interrupt tuple `<0 29 1>`) increments about 96 times/s. The sound
  ping-pong status flips and reserved data buffers change during read-only
  snapshots.
- **Not verified:** the standalone `design_1_wrapper.bit` is not byte-identical
  to the BootGen partition after standard 32-bit byte reversal; its source/build
  mapping is not established. Exact channel packing, sample clock/rate, IQ
  calibration, and waveform quality remain unknown. Do not program the FPGA or
  infer transmit capability from these IRQ/buffer observations.
