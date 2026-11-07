# Stage 11 — eRadioSDR Buildroot package

Date: 2026-11-07

## Source and build

- Source: `research/stage5/OpenZynqSDRApp-upstream`, commit
  `ba5c15b0b90769ebef9562bc251f3f947fab6b32`.
- Buildroot package: `buildroot/external/package/websdr/`.
- Added patch: `0002-explicit-synthetic-test-source.patch`.
- Existing ARMv7 hard-float/glibc SDK and Stage 5 isolated Buildroot output were
  reused. No full Buildroot/toolchain rebuild was done.
- Build command completed with exit code 0:

  ```sh
  PATH="$PWD/build/stage5/websdr-output/host/bin:$PATH" \
    make -C buildroot/upstream \
    O="$PWD/build/stage5/websdr-output" \
    BR2_EXTERNAL="$PWD/buildroot/external" -j2 websdr
  ```

  Buildroot internally invoked CMake with `WEBSDR_TEST_SOURCE_AVAILABLE=ON`.
  It applied both the existing Buildroot portability patch and the new test
  source patch. The subsequent `websdr-reinstall` completed with exit code 0
  and installed the Stage 11 init script into the isolated target tree.
- CMake reports GCC 15.3.0 and ARM `arm-buildroot-linux-gnueabihf` compilers.
- The live interactive build output was not redirected to a standalone full
  compile log. Build results are evidenced by the installed ELF, Buildroot
  package stamp, CMake configuration, and the successful ELF closure check;
  this report does not claim a separately archived full compiler transcript.

## Test-source behavior

`WEBSDR_TEST_SOURCE=1` is required at runtime. In this path the upstream app:

- skips opening `/dev/sdrdma` and `/dev/spidev0.0`;
- skips GPIO line requests and gain writes;
- returns the existing 8-RX/2-waterfall source signature;
- supplies labeled, generated baseband IQ frames and synthetic waterfall
  samples through the same upstream DSP path;
- ignores frequency/waterfall FPGA control writes while leaving UI control
  messages and receiver state inside the original application active;
- appends `SOFTWARE TEST SOURCE: synthetic signal; no ADC or RF input` to the
  original frontend status message.

`main.cpp` no longer requires an Ubuntu-formatted `/etc/issue`; it logs the
issue text if present and continues on Buildroot. No real RF, ADC, hardware IQ,
FPGA compatibility, or browser behavior is established by this compile.

## Build artifact and runtime closure

The stripped target artifact is staged by `tools/package_stage11_deploy.py`:

- `build/stage11/deploy/root/usr/bin/websdr.bin`: 7,345,548 bytes,
  SHA256 `2c43d6176e77d48b72587c9b408cf3eed6d1f3c815b2d9d2c3012ec7f0fe7c9c`.
- ELF: ARM EABI5 PIE, dynamic hard-float executable, target loader
  `/lib/ld-linux-armhf.so.3`.
- Nine missing libraries are bundled privately under `/opt/websdr/lib`; the
  known Stage 9 base already supplies glibc, libstdc++, libgcc, libm, libcrypt,
  and libatomic.
- `tools/check_elf_deps.py` resolved 57 dependency edges across 17 ELF objects
  against a merged Stage 9 base plus this runtime bundle, with no missing
  libraries.
- `tests/test_stage11_service.sh` passed with a mock app: the supervisor set
  `WEBSDR_TEST_SOURCE=1`, kept its RAM log bounded (observed 729,783 bytes),
  and stopped cleanly. This checks service mechanics, not the eRadioSDR binary.
- Source tree for the archive contains about 51.8 MB uncompressed, including
  36.4 MB original upstream decoder/test samples. The gzip archive is about
  35.0 MB; SHA256
  `b9411aebb1c08c97330bbca7d58e25095d9f1e1030ab5236bd0448b5b60ceec3`.

The ELF dependency check is offline evidence. Subsequent physical deployment and
browser observations are recorded in `reports/STAGE11_WEBSDR.md` and
`reports/STAGE11_DEPLOYMENT.md`.

## Follow-up crash investigation (2026-11-07)

The initially packaged binary was deployed and did serve the original UI, but
terminated as browser streams initialized. A captured core surfaced SIGSEGV at
PC 0 with LR in libunwind's ARM filename lookup; the trace is not conclusive.
To isolate this path, the test-source patch now disables application backtrace
unwinding only when `WEBSDR_TEST_SOURCE_AVAILABLE` is enabled, and removes the
test build's libunwind link dependency. This change has been applied to the
package patch and the pinned source working tree. A clean patch dry-run passed.
The resulting full app rebuild completed and removed the `libunwind` NEEDED
entry. It has not reproduced the prior crash through repeated physical browser
sessions and reboot. The browser patch also adds a concise test-source label to
the original frontend time-display area; the upstream page and controls remain
intact.

## Final physical-test build

- Rebuild after the unwind isolation: `logs/stage11-rebuild-unwind.log`;
  compile/link completed successfully. The later incremental embedded-frontend
  rebuild is recorded in `logs/stage11-frontend-rebuild.log`.
- Final target app: `build/stage11/deploy/root/usr/bin/websdr.bin`, 7,345,548
  bytes, SHA256
  `9d7a73c17c1fe126d095163c7dce1c3f94393107c7f6598fbee0f125ab616ba9`.
- Final test-source archive: 34,959,745 bytes, SHA256
  `4becaa2e9445cfca84f004134c77a2ba7caddddcec95962df273ee6801a06890`.
- The final dependency closure resolved 52 edges across 16 ELF objects with
  zero missing dependencies. `readelf -d` shows no `libunwind` dependency.
- Final package patch was applied to a clean archive of the pinned source after
  the Buildroot portability patch; dry-run succeeded. See
  `buildroot/external/package/websdr/0002-explicit-synthetic-test-source.patch`.
