# Stage 11 — FPGA and SDRDMA readiness

## Previously confirmed platform evidence

Historical reports establish that the NAND boot FSBL loaded a PL partition and
printed `FPGA Done !`; a prior Buildroot runtime reported FPGA Manager
`operating`. Stage 5's passive SDRDMA observer saw a sound IRQ at about 96.06
Hz and stable changes in the reserved sound buffers for 60 seconds, with no
observed sequence gaps, unstable copies, or queue drops. See
`reports/FPGA_COMPATIBILITY.md` and `reports/SDRDMA_PHYSICAL_TEST.md`.

The active BootGen PL partition was correlated with the archived SDR package,
but the exact HDL source identity, sample format/rate, tuning semantics, and
application driver's ABI compatibility remain unverified. The old application
expects `/dev/sdrdma` with its historical ioctl ABI; the temporary read-only
stream interface is not ABI-compatible. The old app's hardware startup can
write SPI and GPIO.

## Stage 11 safeguards

The Stage 11 test-source branch returns before opening SDRDMA, SPI, or GPIO and
generates explicitly labeled software test data. The staged configuration
disables GPS. No FPGA bitstream was loaded, no FPGA register was changed, no
SDRDMA module was loaded, and no test was run against live PL hardware.

## Current physical state (Stage 11 audit)

The board was reached using UART-verified SSH host identity. During the initial
Stage 11 read-only audit, FPGA Manager reported `operating`; this only confirms
the manager's reported state, not a specific bitstream or SDR functionality.
No FPGA bitstream was loaded, no FPGA register was changed, no SDRDMA module was
loaded, and no new hardware SDR test was run. The Stage 11 synthetic source
path suppresses SPI/GPIO and SDRDMA access. Historical Stage 5 stream evidence
is not a Stage 11 retest.

## Future hardware path

Once a separate future task authorizes hardware RX, first reconcile the exact
PL design and driver ABI, IQ packing/rate, cache/DMA ownership, IRQ mapping,
SPI command protocol, and receive-only controls. Protect against gain GPIO
side effects and prevent any transmit path from being invoked. This validation
is not a prerequisite for the current software-only browser test source.
