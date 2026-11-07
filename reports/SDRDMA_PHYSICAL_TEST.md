# SDRDMA physical test status

## Current status: raw SDRDMA stream verified; IQ semantics remain unverified

The candidate Buildroot image was booted on the physical board and a temporary
read-only capture driver was exercised. A clean 60-second run delivered 5,760
frames at 96.06 frames/s, with zero sequence gaps, unstable reads, or queue
drops. This verifies stable movement of data from the documented sound buffer
window into Linux userspace. It does **not** yet verify I/Q encoding, sampling
rate, tuned RF reception, or end-to-end WebSDR operation. See the detailed
measurements below.

After the operator's latest physical reset, SSH was verified against the host
key fingerprint read directly from the UART root console. The board is again
running the Buildroot RAM image (`Linux 5.15.36-xilinx-v2022.2`, `MemTotal`
1,026,252 kB, `CmaTotal` 16,384 kB). The temporary stream module is unloaded,
`/dev/sdrdma*` is absent, `/proc/mtd` has no NAND devices in this DT, and the
root filesystem is initramfs. No NAND or SD writes, UBI attach, FPGA
reconfiguration, or transmit operation occurred. The current SSH host key is
ephemeral (`dropbear -R`); its fingerprint matched between UART and SSH.

## Historical pre-test state (superseded below)

This stage does not claim the SDRDMA path is restored. The physical Buildroot
test from Stage 4 confirmed two CPUs, 1 GiB RAM, a 16 MiB CMA, FPGA manager
`operating`, and an `openzynqsdr` platform device from the saved DT. It also
confirmed no SDRDMA module/driver, `/dev/sdrdma`, or handler in `/proc/interrupts`.
The old module has **not** been inserted. No SPI command has been sent to the PL,
no GPIO was changed, and no bitstream was loaded.

## Initial readiness gate (historical; superseded by physical results below)

- **Confirmed:** historical driver has three rising-edge GIC SPIs (hwirq 29–31)
  and fixed DDR capture windows in the 2 MiB `no-map` area.
- **Confirmed:** IRQ-only testing can be performed before copying data if a new
  diagnostic module handles only `request_irq`/counters and touches no MMIO/DDR.
- **Unknown:** whether the currently configured PL image connects those IRQs,
  whether it asserts them periodically, and whether buffer status/word layout
  matches the v11 driver.
- **Unknown:** channel rate, actual 32-bit word encoding, cache/order semantics,
  overrun behavior and expected useful throughput.
- **Not safe to infer:** a successful FPGA manager `operating` or FSBL `FPGA Done !`
  means the SDR design is compatible or sampling.

## Planned sequence recorded before the physical test

1. Preserve the current Stage 2 FIT and SHA256; boot a separate matching 5.15.36
   kernel/DT/initramfs FIT to RAM, with no NAND/SD writes or FPGA configuration.
2. Verify CPU/RAM/map/interrupt-controller, network/SSH and rootfs before
   touching the SDR node. Confirm no NAND controller or SD mount.
3. Load a temporary IRQ-counter-only driver. It must not map or read fixed
   addresses, change IRQ type, configure SPI or write GPIO. Record Linux virq,
   hwirq, `/proc/interrupts` deltas and `dmesg`.
4. If IRQs occur at a stable non-storming rate, capture a short before/after
   count window. If none occur, stop and investigate bitstream identity/routing;
   do not guess and enable random SPI commands.
5. Only with verified PL ABI and a separately reviewed read-only capture driver,
   perform bounded memory copies at the documented offsets. Check guard words,
   monotonic counters/status, data variation, CPU load and drops before long run.
6. Tune/start RX only with known command protocol and an RF-safe input terminated
   into the receiver. Never enable a transmit path for this task.
7. Record sample format/rate, requested bytes, overrun/drop counters, sustained
   throughput, CPU load, IRQ counts and test duration; stop/reset procedure must
   leave PL/IRQ inert before unloading driver.

The passive diagnostic module source is prepared in
`research/stage5/sdrdma-irq-observer/`; it intentionally does not access fixed
DDR windows or control FPGA. It was later compiled and loaded on hardware; see
the physical results below.

## Results summary

| Measure | Result |
|---|---|
| Candidate FIT hash / kernel / DT | FIT `5504554c…4799f6`; Linux `5.15.36-xilinx-v2022.2`; known-good Stage 2 DTB |
| PL identity/version | Partition correlated with archived image; PL ABI/version not exposed |
| Linux virq ↔ GIC hwirq | 52/53/54 ↔ 61/62/63 |
| Sound/WF IRQ counts and duration | Sound IRQ0: 5,760 in 59.961 s (~96.06 Hz); WF IRQs not observed active |
| Captured bytes / seconds | 73,889,280 frame bytes / 59.961 s; 73,728,000-byte payload |
| IQ word layout and sample rate | Unknown; data is changing raw 32-bit words |
| Loss/overrun count | 0 gaps, unstable frames, and queue drops in clean run |
| CPU utilization / sustained stability | 0.56% aggregate busy; clean 60-second run |

No radiated transmission is allowed by this procedure. Stage 4's already tested
RAM image remains the rollback FIT; switching back requires U-Boot/RAM reload or
reset and is transient only. No rollback image is written to media.

## Stage 5 current status (2026-11-04)

The following build/transfer notes record the state before the successful
physical transfer described later in this report; pending-boot claims below are
historical and superseded by the later results.

The local candidate kernel, FIT, and passive IRQ observer module are now built
and offline-verified. The observer module is present in the candidate initramfs
at `/lib/modules/5.15.36-xilinx-v2022.2/extra/sdrdma_irq_observer.ko` and has
vermagic `5.15.36-xilinx-v2022.2 SMP preempt mod_unload modversions ARMv7 p2v8`.
It requests the three DT IRQs only; it performs no MMIO, DMA, FPGA, SPI, GPIO, or
fixed DDR access. Candidate FIT SHA256 is
`5504554c220214f5373f897bc263b240294ec7d4a8b8ca9b5dc4b5d6534799f6`.

**At that point the physical test had not run.** The only prepared TFTP listener on the host is the
root-bound UDP/69 server; current local user cannot bind it (`sudo -n` fails).
A dedicated single-image read-only Stage 5 server is prepared, requiring root
only to bind UDP/69. Do not proceed to reboot until that server can be started
and is confirmed listening. Afterward, use the previously validated U-Boot
volatile transfer path: server `192.168.1.51`, board `192.168.1.59`, TFTP load
address `0x08000000`, FIT configuration `#conf-ram`; preserve the current
Stage 2 FIT for fallback. TFTP request and transfer must be captured in UART
and server logs. This physical launch will replace RAM-resident Linux and
requires a reset/U-Boot entry; it will not write NAND/SD or program FPGA.

No SDRDMA IRQ, IQ flow, loss/throughput, or CPU-load result is claimed until
that boot and the observer load are actually performed. SDR capture is still
blocked on proving FPGA/driver ABI and safe capture semantics.

## Stage 5 initial U-Boot/RAM-transfer progress (2026-11-04; superseded)

- A reboot from the Stage 2 RAM Buildroot reached FSBL and U-Boot on UART.
  Capture: `logs/stage5-uart-reboot.bin` and `.events.jsonl`.
- FSBL banner identifies NAND boot and loads the BOOT.BIN PL partition; it prints
  `FPGA Done !`. This confirms the FSBL/bitstream path executes, not that the
  loaded logic implements the SDRDMA ABI. No NAND command was issued from Linux
  or U-Boot. U-Boot reports 512 MiB DRAM, despite the physically running Linux
  previously reporting 1 GiB; the chosen TFTP address `0x08000000` is below both
  reported bounds, and Stage 4 used that same address successfully.
- U-Boot version is `2022.01`; environment CRC is invalid and defaults are used.
  `ipaddr`/`serverip` were unset. Volatile `setenv` set board IP `192.168.1.59`
  and server IP `192.168.1.51`; `ping 192.168.1.51` succeeded. No `saveenv`.
- First `tftpboot` attempt did not transfer bytes. The prepared server's
  90-second idle timeout expired before the RRQ. U-Boot remained at `Zynq>`;
  the server reported no logged request, and the candidate hash was unchanged.
  Server wait was increased to 900 seconds. The listener must be started again
  before repeating `tftpboot`; no `bootm` has run for Stage 5 yet.

## Physical Stage 5 results (2026-11-04)

### Candidate boot and platform

- Candidate FIT `build/stage5/fit/websdr-stage5-observer.itb` was transferred
  read-only via TFTP to DDR `0x08000000`; server recorded 7,867,920 bytes and
  SHA256 `5504554c220214f5373f897bc263b240294ec7d4a8b8ca9b5dc4b5d6534799f6`.
  U-Boot `iminfo` and `bootm` verified all FIT SHA256 subimage hashes.
- The rebuilt 5.15.36 Xilinx kernel booted on the board. UART capture is
  `logs/stage5-uart-boot.bin`. SSH verified two CPUs, `MemTotal=1026252 kB`,
  `CmaTotal=16384 kB`, initramfs root, Ethernet/Dropbear, FPGA manager
  `operating`, no `/proc/mtd` entries, and the SD was enumerated but not mounted.
  NAND is disabled in the booted DT. No NAND/SD write or FPGA programming was
  performed.
- The kernel reports 1 GiB from the Stage 2 DT. U-Boot still reports only
  512 MiB; `0x08000000` is below both reported limits. This mismatch remains
  unresolved for future bootloader work.

### IRQ and buffer observations

- The historical node resolved IRQ index 0/1/2 to Linux virq 52/53/54 and GIC
  hwirq 61/62/63. IRQ0 ran at about 96 Hz; IRQ1/2 remained at zero. The
  `interrupts` DT tuples are `<0 29 1>`, `<0 30 1>`, `<0 31 1>`; GIC SPI IDs
  acquire the 32-offset in Linux hwirq numbering.
- A passive IRQ observer was loaded first. A separate read-only snapshot module
  then used the source-documented `ioremap`/`ioread32`/`memcpy_fromio` path at
  `0x1f400000`; the DT marks the 2 MiB SDR window `no-map`, and
  `/proc/iomem` begins ordinary System RAM at `0x1f600000`.
- Two consecutive 12,800-byte ping-pong payloads differed. Over 960 snapshots
  in 9.801 s, 942 payloads were unique, matching the 942 IRQ0 increments; there
  were 18 repeated polls and two status-before/status-after races. The data was
  nonconstant. Raw artifact:
  `build/stage5/fit/sdr-samples-960.bin` (12,303,360 bytes), SHA256
  `3dc9343823c4c1ead0b2dfda1254c2b1c8f72811a5738f57cbccb9171fa1f15f`.
- A further 60 s read-only run took 5,760 snapshots (73,820,160 bytes) in
  58.506 s at 98.45 reads/s. IRQ0 increased by 5,619, or 96.04 Hz; CPU busy
  time from aggregate `/proc/stat` was 0.68% across two CPUs. The read operation
  returned the documented buffer size on every iteration; no kernel errors
  occurred during this run. It did not use a queue or sequence counter, so this
  alone cannot prove end-to-end losslessness.
- Captures only show that the FPGA writes changing data into the historical
  sound ping-pong windows and raises IRQ0. The exact 32-bit I/Q packing, sample
  rate, RF tuning, analog input validity, and waveform quality remain unverified.
  No SPI commands, GPIO changes, or transmit path were exercised.

### Queued read-only stream result

- An initial queue-driver unload oopsed because my temporary module replaced the
  misc-device's driver data pointer. I corrected it, rebuilt the module and
  verified `rmmod` succeeds without an oops. This was not the historical v11
  driver.
- The first clean 960-frame read returned 960 unique payloads over 9.97 s
  (96.29 frames/s), with zero sequence gaps, zero torn snapshots, and zero queue
  drops. Each frame contains 3,200 32-bit words (12,800-byte payload); all
  payloads changed, state alternated 480/480, and frame timestamps were
  monotonic. Artifact `build/stage5/fit/sdrdma-stream-960.bin` is 12,314,880
  bytes, SHA256
  `d71644934d9b35b75ae7c7f6015c563d303c9cfbbabd2277a9172fce9fab8f2f`.
- The first minute-long attempt started with an old idle full queue and included
  4,105 gaps accumulated before its active read window; it is excluded as a
  clean loss test. After unloading/reloading to reset counters and starting the
  reader immediately, the clean minute test completed with zero gaps/drops.

### Independent offline validation of saved stream

The 960-frame artifact was reparsed locally with
`tools/analyze_sdrdma_capture.py`; output is saved in
`logs/stage5-sdrdma-capture-analysis.txt`. The parser verified 12,314,880 bytes
as 960 fixed records (28-byte packed metadata plus 12,800-byte payload),
sequences 1–960 with no gaps, 960 distinct payload hashes, 480/480 ping-pong
states, no before/after state mismatches, and drop counter zero throughout.
Frame timestamp deltas were 10.250–10.573 ms (median 10.416 ms) over a
9.989-second recorded span. This validates capture framing and internal
counters, not the meaning of sample words, IQ packing, sample rate, tuning, or RF
content. The low count of distinct signed 32-bit payload values is retained as
a clue for future HDL/source correlation, not interpreted as a signal format.

### Current criterion status

- **Confirmed:** candidate kernel boots; SDR node binds to an IRQ observer; one
  of three PL IRQs is active at approximately 96 Hz; sound ping-pong memory
  changes and can be read without control writes; read-only access remained
  stable for one minute.
- **Confirmed:** a temporary read-only queue driver delivered a clean 60-second
  stream with zero queue drops or sequence gaps; its load/unload path was
  verified on hardware.
- **Still unknown:** I/Q word interpretation, sampling rate, calibrated RF input
  quality, and end-to-end WebSDR application operation. The tested driver is a
  safe bring-up implementation, not yet the finished production driver.

### Recovery correction after physical reset

The operator pressed the board Reset button after the oops. UART then captured
FSBL NAND boot, `FPGA Done !`, U-Boot 2022.01, and a `Zynq>` prompt. The earlier
DTR/RTS pulses had no effect. U-Boot still reports a bad environment CRC and
uses defaults; volatile `ipaddr=192.168.1.59` and `serverip=192.168.1.51` were
set, and ping to the host succeeded. No `saveenv` was used. The board is
The board subsequently booted the Stage 5 RAM FIT again. Its latest state is
documented in the clean stream-test section below; no further NAND/SD writes
were performed.

### Clean queued-stream test

After correcting the misc-device drvdata handling and confirming clean module
removal, the driver was reloaded with fresh counters. The reader started
immediately in the same SSH shell. It received 5,760 frames in 59.961 s
(96.06 frames/s; 1,229,593 B/s payload, 1.173 MiB/s), with `seq_gaps=0`, `unstable=0`, and
`drops=0`; stats progressed from IRQ count 3, queue 3, drops 0 to IRQ count
5,760, queue 0, drops 0. Aggregate CPU busy time was 0.56% across two CPUs
during capture. The C reader wrote to `/dev/null` on the board, so no sample
file was stored there. Summary: `logs/stage5-sdrdma-stream-60s-clean.log`.

After the test, the module was unloaded cleanly. Leaving the producer running
without a consumer fills the bounded ring and increments its drop counter; the
test must start the consumer with the producer or unload the module when idle.
