# WebSDR application port to Buildroot

## Current status — offline cross-build succeeded; hardware use is not qualified

The pinned upstream application was cross-compiled for the Buildroot ARMv7
hard-float/glibc toolchain. This is a build result only: the executable has not
been launched on the board. The raw stream's IQ format/rate remain unknown and
the app's legacy hardware controls can issue SPI/GPIO operations.

- Source: `research/stage5/OpenZynqSDRApp-upstream`, commit
  `ba5c15b0b90769ebef9562bc251f3f947fab6b32` (not yet proven identical to the
  exact application installed in the historic SD image).
- Buildroot package: `buildroot/external/package/websdr/`; isolated output at
  `build/stage5/websdr-output/`, initialized from `websdr_ram_defconfig` with
  `BR2_PACKAGE_WEBSDR=y` and the ARMv7 hard-float glibc toolchain.
  Command completed with exit status 0:

  ```sh
  PATH="$PWD/build/stage5/websdr-output/host/bin:$PATH" make -C buildroot/upstream O="$PWD/build/stage5/websdr-output" BR2_EXTERNAL="$PWD/buildroot/external" -j2 websdr
  ```
- Package dependencies: FFTW3f + threads, zlib, FDK AAC, libgps, libunwind,
  SQLite (required by upstream CMake configuration but absent from the final
  ELF `DT_NEEDED` list with HFDL disabled), libcurl, libconfig++, libgpiod, and
  libxcrypt. CMake found its declared dependencies through Buildroot pkg-config
  metadata. SQLite is a candidate to remove from a leaner follow-up package.
- Executable: `build/stage5/websdr-app/websdr.bin` (stripped, 7,341,452 bytes),
  SHA256 `e11390acbb90f81f62c57965c48e7a4ecb2bef33c0b1b6eeeaf046f60b90639a`.
  The retained unstripped binary is 35,017,848 bytes, SHA256
  `9cc95d63a859a862916ee96fcfde80b0855fabc4a5ab4fec5cffc22104863a26`.
- ELF: 32-bit little-endian ARM EABI5 PIE, hard-float ABI, interpreter
  `/lib/ld-linux-armhf.so.3`. The offline dependency checker resolved 57
  `DT_NEEDED` edges across 17 target ELF objects with no missing libraries.
- The test target tree is 91 MiB. App defaults are installed under `/etc/websdr`;
  bundled sample data is separated under `/srv/websdr/samples` (about 35 MiB).
  These paths are packaging results, not yet validated against runtime code.
- Build log: `logs/stage5-websdr-build.log`; source patch and package hash are
  adjacent to the package recipe. The build emitted upstream compiler warnings,
  including possible uninitialized reads in receive/UI code; review those before
  production use.

The Buildroot test configuration includes the application in its target tree;
this does not alter the separately saved Stage 2 FIT. No app was copied to or
started on hardware. No NAND, SD, FPGA, SPI, or GPIO was changed during this
port.

### Build adaptations

The package patch replaces a Debian-specific static library path with pkg-config,
uses Buildroot's FDK AAC library instead of the bundled old ARM `.so`, and
prevents CMake from downloading mutable EiBi data or executing a target-compiled
generator. A native host generator uses the EiBi data shipped in the pinned
source. Asset minification is optional and disabled by default. The port also
sets C11/GNU feature definitions for GCC 15 compatibility, supplies the missing
FT8 message API declaration, and separates sample installation from config.

`tools/check_elf_deps.py` performs the offline shared-library closure check. The
package source tarball SHA256 is pinned in `websdr.hash`. This is one successful
build; byte-for-byte reproducibility has not yet been demonstrated.


## Stage 5 physical qualification update

The physical read-only bring-up driver delivered a clean 60-second sequence
from the historical sound ping-pong window (5,760 frames, 96.06 frames/s,
zero observed gaps/drops/unstable copies). The samples are changing, but their
I/Q packing, sample rate, tuning state, and RF meaning have not been established.
Therefore this is evidence of a stable raw PL-to-DDR-to-CPU capture path, not
yet evidence that `websdr.bin` can consume valid receiver IQ.

The application has now been cross-compiled offline as recorded above, but it
has not been launched. Its expected `/dev/sdrdma` ioctl ABI does not match the
temporary `/dev/sdrdma-stream-ro` bring-up interface, and tuning code can issue
SPI commands and request GPIO outputs. Do not launch it against the live FPGA
until the historical PL command protocol and analog receive path have been
reviewed. A physical app test must wait for verified IQ format/rate and a
reviewed RX-only startup sequence.

## Driver ABI and hardware side effects found in source

Static source review shows the app cannot safely be started merely to test the
link. `main.cpp` calls `peri_init()` during startup. That routine opens
`/dev/spidev0.0` and `/dev/sdrdma` read/write, requests GPIO MIO 28/29/30, then
`rf_attn_set(0)` shifts a gain code to the AD8370 through those GPIO lines. SPI
frequency/control messages are six bytes at 5 MHz; command IDs are 1 (RX DDS),
2 (waterfall DDS), 3 (waterfall decimation), and 4 (start waterfall). The RX
frequency command changes PL state. Although several antenna/PGA/dither calls
are stubs, the gain GPIO operation is active.

The production ioctl ABI in `zynq/ioctl.h` uses `_IOWR('Z', 6, rx_read_op)`; the
request contains destination pointer, exact length, and result. The historical
frame size is 3,200 32-bit words = 12,800 bytes (8 channels × I/Q × 200 bursts).
The temporary `/dev/sdrdma-stream-ro` node instead returns a framed `read()`
record with a metadata header plus the 12,800-byte payload. Matching payload
size does not establish matching sample format, channel order, or rate. A
read-only ABI adapter is technically possible, but do not bind it to the app
until the RF data meaning is known; the historical driver's u32 user-pointer
copy ioctl is not suitable for direct use as a safety substitute.

## Source and data path

The archived application is `OpenZynqSDRApp61v3` from the prior SD installation;
the Buildroot build above uses the pinned public upstream commit and has not been
proven byte-identical to that archive. It builds an ARMv7 hard-float `websdr.bin`
(C++11/C). Platform-specific calls are under `zynq/`; HTTP, networking,
demodulators and UI are mostly in-tree. Source opens `/dev/sdrdma` and
`/dev/spidev0.0`, uses libgpiod, and expects config/sample paths. `gps_init()`
restarts `/etc/init.d/gpsd`, so its startup path needs an explicit service and
privilege review. No Buildroot app process was launched.

The historically archived CMake uses `ExternalProject` downloads for optional
HFDL and hard-codes `/usr/lib/arm-linux-gnueabihf/libconfig++.a`. The Buildroot
package patch disables HFDL external downloads and resolves enabled libraries
through pkg-config. A separate HFDL package is still needed before enabling it.

## Dependency model and runtime requirements

- Runtime shared dependencies found in the prior audit: glibc/loader, libstdc++,
  libgcc, crypt, libgpiod, zlib, fdk-aac, libgps, libunwind, libcurl and FFTW3f
  (some components may be static depending on final CMake link resolution).
- SQLite is detected by CMake and HFDL optionally adds liquid-dsp/libacars.
- Web assets are embedded/generated into C++ sources; inspect `edata`/minify
  commands and turn host generators into explicit host dependencies.
- Userland hardware dependencies: Dropbear/network base, `/dev/spidev0.0`,
  GPIO character device, the versioned SDRDMA ioctl ABI, and compatible FPGA
  bitstream. None can be omitted from an SDR receiver profile.
- Python and Node.js are not required by this C++ executable's core data path;
  tools/UI build may have host-only tooling that must not leak to target.

The offline ARM ELF dependency checker now resolves the concrete shared-library
closure listed in the current-status section. This list describes runtime and
hardware-facing requirements; it does not prove the radio data path.

## Packaging and runtime controls status

1. **Done for the offline build:** pinned Buildroot package, pkg-config library
   discovery, and an explicit dependency set. SQLite remains a build-time
   requirement only because upstream CMake declares it required; it is absent
   from the app ELF dependency closure with HFDL disabled and can be removed in
   a lean follow-up patch.
2. **Done:** target build does not perform network downloads; HFDL is disabled.
   Supporting HFDL later needs separately pinned Buildroot packages for its
   dependencies.
3. **Partial:** minification is optional and disabled; embedded assets build.
   Host/build timestamp and host name are still compiled into the application,
   so reproducible byte-identical output is not yet established.
4. **Partial:** config and bundled samples install to `/etc/websdr` and
   `/srv/websdr/samples`. Mutable config policy, SD data mounts, recordings, and
   clear no-SD runtime behavior still need implementation.
5. **Not done:** startup has no compatibility gate yet. Add kernel/DT/FPGA/driver
   ABI hashes and required node/GPIO checks before enabling a profile.
6. **Not done:** runtime privilege separation and GPIO/SPI control helper review.
   Source `gps_init()` also restarts the gpsd init script and must be reconciled
   with a least-privilege service model.

## `sdr-receiver` profile draft

The existing `buildroot/external/board/websdr/overlay/etc/websdr/profiles.d/sdr.json`
is only a draft and is not activated. Profile needs are:

- requires verified RX-only PL image, matching SDR capture driver and receiver
  input (not an unverified TX function);
- services: network/SSH baseline, SDRDMA control/read interface, WebSDR;
- devices: `/dev/sdrdma`, `/dev/spidev0.0`, explicitly assigned GPIO lines;
- optional SD bundle: app, libraries/extensions, web/sample data and IQ recording;
- startup fails closed when compatibility hashes/resources do not match; without
  SD, leave the base diagnostic profile available.

## Work not yet done

The offline cross-build and dependency closure are complete. Runtime behavior,
ABI compatibility, IQ format/rate and valid RF receive have not been proven.
Next: design a read-only adapter from the temporary stream interface to the
application's expected interface, gate hardware-control calls, then test under a
known RX-only PL setup after reviewing the radio path. Keep the current app
package as an SD-side extension; the base system must remain usable without SD. A
successful link alone is not proof of radio data-path correctness.
