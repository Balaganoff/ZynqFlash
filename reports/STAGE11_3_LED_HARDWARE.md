# Stage 11.3 — Antminer XC7010 LED control

Date: 2026-11-07. Target: Antminer S9 XC7010, NAND Buildroot at `192.168.1.53`; SD absent. No NAND layout, bootloader, FPGA, or EN1–EN9 lines were changed.

## Board references and pin map

The board schematic used is [AntMiner_ControlBoard_XC7010, Rev V1.0 (PDF)](https://cdn.hackaday.io/files/1931608264157440/eSnyne%28S9%29%20Schematic.pdf), sheets 3–6. A visual board reference is the [Antminer S9/Zynq control board photograph](https://habr.com/ru/articles/898490/). The schematic confirms:

| LED | Net / pin | GPIO offset | Drive | Result |
|---|---|---:|---|---|
| D15, 3.3PWR | power rail | — | hardware | Not touched |
| D1, DONE | FPGA DONE circuit | — | hardware | Not touched |
| D2, green | PS_MIO15_LED | 15 | Active low; LED/resistor to V3P3, sink from MIO | Tested |
| D3 red | PS_MIO37_LED_R → Q3 | 37 | Active high into 2N7002 gate | Tested |
| D3 green | PS_MIO38_LED_G → Q2 | 38 | Active high into 2N7002 gate | Tested |
| D5 | BANK35_L7P_LED | PL | FPGA output | Not driven |
| D6 | BANK35_L8P_LED | PL | FPGA output | Not driven |
| D7 | BANK35_L6P_LED | PL | FPGA output | Not driven |
| D8 | BANK35_L9P_LED | PL | FPGA output | Not driven |

D3’s N-channel MOSFET low-side drivers mean a high MIO gate turns the corresponding color on. D2 is wired in the opposite sense and is on when MIO15 is low. These polarities are derived from the schematic and match GPIO logical active-low/high configuration; optical output was not observed by a camera, so a damaged LED itself cannot be ruled out solely from remote software evidence.

The schematic maps EN1–EN9 to MIO28–36. Those offsets were not requested or toggled and remain reserved for future peripherals.

## Linux GPIO and pinmux evidence

Measured on the running board:

- `/dev/gpiochip0`, label `zynq_gpio`, 118 lines, legacy base 906. Software uses gpiochip **offsets**, never global GPIO numbers.
- Linux `gpio-zynq.c` maps offsets 0–31 to MIO0–31 and 32–53 to MIO32–53; thus offsets 15, 37, and 38 correspond to the schematic MIOs.
- No gpio-leds nodes or GPIO hogs exist in the live Device Tree. `/sys/class/leds` contains only `mmc0::`.
- The live pinctrl node defines the Zynq pin controller but no alternate pinctrl state for MIO15/37/38. Read-only SLCR MIO register values were MIO15 `0x00000600`, MIO37 `0x00000200`, MIO38 `0x00000200`. In the pinned Xilinx Linux pinctrl source, the mux field is bits 1–7 and GPIO function selector is zero; all three register values have that field clear. This confirms GPIO mux selection without changing pinmux.
- `gpiod_line_is_free()` and output-line requests succeeded for each line. The controller subsequently acquired all three lines exclusively. No LED or other driver claimed them.

Relevant pinned source is `research/sources/linux-xlnx-2022.2/drivers/{gpio/gpio-zynq.c,pinctrl/pinctrl-zynq.c}`. The current live DT snapshot is `research/initial-audit/live.dts`.

## Physical GPIO pulse tests

`tools/led_gpio_probe.c` was cross-compiled for ARMv7 hard-float and run on the board using the already-installed libgpiod 2.2.3. Every test used a 250 ms pulse, checked active and inactive values through libgpiod, and released the lines afterward. The probe stopped on any busy/unavailable line.

Captured output (`logs/stage113-led-probe-final.txt`):

- D2 MIO15: active readback 1, inactive 0, requested as active-low.
- D3 green MIO38: active 1, inactive 0.
- D3 red MIO37: active 1, inactive 0.
- D3 red and green together: active readback `1,1`, then inactive `0,0`.

ARM probe SHA256: `3bc56c6cd7384f3751c3b1dd4f99cefb00f37453cfdd07e0439b1e7141732b11`.

This is a physical pin-control and output-register test. After installation, the user visually confirmed the red LED pulsing at about 1 Hz in the no-ADC state and repeating green double flashes while the WebSDR interface was open. The visual behavior matches the controller states and confirms that the LED packages illuminate.

## Controller and event integration

Added `buildroot/external/package/websdr/led-controller.c`, built as `/opt/websdr/bin/led-controller` against the existing libgpiod. It is a separate process and retains line ownership; it polls `/proc/net/tcp{,6}` every 250 ms for established connections to port 8073, so the SDR processing thread is not involved. The monitor sees TCP clients on that port (including a browser’s persistent WebSockets), not a semantically authenticated receiver session.

Control transport is a root-owned Unix datagram socket `/run/led-controller.sock`; the CLI is `led-controller event NAME`. Supported states: `system_ready`, `websdr_starting`, `websdr_running`, `client_connected`, `client_disconnected`, `sdr_processing`, `no_adc`, `warning`, `error`, `off`, `enable`, and `disable`. `disable`/`off` force all software-controlled LEDs off; `enable` resets to ready. Disable is runtime-only and does not persist through reboot.

Patterns and priority:

1. error — red fast blink;
2. warning — periodic red flash;
3. connected client — green double pulse;
4. no ADC — slow red heartbeat;
5. SDR processing — green short-period pulse;
6. WebSDR running — green steady;
7. starting — D2 blink;
8. system ready — D2 steady.

The separate SysV service `S97leds` starts before `S98websdr`. The WebSDR supervisor emits starting, running, no-ADC, error-on-process-exit, and system-ready-on-stop events. After the HTTP service becomes ready, it briefly emits `websdr_running` and then latches `no_adc` for the synthetic source. Client connection/disconnection is detected outside the SDR process by the controller. The actual ADC path is absent, so `sdr_processing` is an available API state but is not emitted in this test deployment. Recoverable internal errors that do not terminate the backend are not currently instrumented.

Changed files are also in the Buildroot package so a future image rebuild carries the feature: `S97leds`, modified `S98websdr`, and the controller C source. The deployment helper includes the binary and init script. Current board hashes:

- controller: `e85ad8c1c53869474d37de8ce1e7256ca7df21cf68e70b2d0658f97b71baa4b1`
- `S97leds`: `c7a0806067ead7470ad4a17e7d88e7b35ea20322c7dee26ec630cbd036dbf425`
- `S98websdr`: `c43da2f33b4ea4152c124d51846a52e506f3ae62665110e13ec9f56180db8f2f`
- original pre-integration `S98websdr` backup: `backups/stage113-S98websdr-before-led-integration`, SHA256 `cee85813c4e78527e64ecdd7fcfa47286b1248d14e575691d45dbbc9be3205d0`.

## Reboot and service check

A reboot was captured in `logs/stage113-reboot-uart.bin`; its bounded text summary is `logs/stage113-reboot-uart-summary.txt`. UART confirms NAND boot, kernel/UBIFS root, and Ethernet link-up. After reboot:

- SSH returned and host remained `websdr`.
- `/dev/mmcblk0` remained absent; SD was not used.
- Linux reported `MemTotal=1026248 kB` and `MemAvailable=970152 kB`.
- `S97leds` left `/opt/websdr/bin/led-controller daemon` running, and logs show `system_ready`, `websdr_starting`, `websdr_running`, and `no_adc` in order.
- WebSDR remained running and local HTTP 8073 returned 200.
- A separate TCP connection test produced `client_connected tcp_sessions=1` and `client_disconnected` in the controller log.
- During normal use, the user observed red about once per second with no ADC, then repeating green double flashes when the WebSDR page was open. The controller log at that point contained `client_connected tcp_sessions=1`; the WebSDR page returned HTTP 200.
- Root UBIFS retained about 150.7 MiB free. No NAND raw/MTD operation or FPGA change occurred.

Post-reboot evidence: `logs/stage113-postboot.txt`. The old WebSDR init script remains backed up on target at `/etc/init.d/S98websdr.pre-led` and locally as above.

## Future Hardware Control API boundary

Only LEDs are implemented. Keep future device drivers behind separate typed modules and exclusive resource ownership:

- LED indicator outputs (implemented);
- GPIO output and input lines (future, with explicit board-line allowlist);
- I2C devices;
- SPI devices;
- attenuators, antenna switches, and preamps as typed logical operations above GPIO/I2C/SPI.

The J1–J9 EN1–EN9 signals are not generic GPIOs for this task and must remain disabled until a device-specific electrical interface, safe polarity, current/load limits, pin ownership, and failure state are documented. D5–D8 require a future FPGA bitstream/constraints review; the exact schematic package labels are recorded above. No bitstream change was made.

## Result

The MIO output pins are confirmed free, muxed as GPIO, and controllable with verified electrical readback. The LED controller and WebSDR state integration are installed and start automatically after NAND boot without SD. GPIO tests, reboot evidence, controller logs, and the user's direct visual observation confirm the LEDs illuminate with the intended state patterns.

Final package-stage archive SHA256: `1698a844eea7a5f40bbf24d1bce9efe9014272652cdd96b0126101441b5b8e5a`. The package-stage tree contains the new controller and both init scripts; the board runtime files match their recorded SHA256 values. The latest controller log contains no `set ... GPIO` failures.

## Maintenance notes for the next session

- Controller implementation: `buildroot/external/package/websdr/led-controller.c`.
- Board mapping / electrical assumptions: `reports/STAGE11_3_LED_HARDWARE.md` and the schematic link above.
- Probe utility: `tools/led_gpio_probe.c`; existing ARM executable: `build/stage11/led_gpio_probe`.
- Runtime files: `/opt/websdr/bin/led-controller`, `/etc/init.d/S97leds`, and `/etc/init.d/S98websdr`.
- Controller event log: `/tmp/led-controller.log`; WebSDR supervisor/app log: `/tmp/websdr.log`; socket: `/run/led-controller.sock`.
- Useful operations on the board: `/etc/init.d/S97leds {start|stop|restart|disable|enable}`; send a state with `/opt/websdr/bin/led-controller event no_adc` (replace with a supported state). `disable`/`off` disables software LED output until `enable`; this is runtime state and resets at reboot.
- The client detector polls established TCP entries for local port 8073 at 250 ms. A visible green double pulse indicates a client connection on the WebSDR port; it may also count an admin or other TCP session on that port, because it does not inspect WebSocket authentication or receiver protocol messages.
- To rebuild the controller with the pinned Buildroot toolchain:

  ```sh
  TC="$PWD/build/toolchains/armv7-eabihf--glibc--stable-2026.08-1"
  "$TC/bin/arm-buildroot-linux-gnueabihf-gcc" -Wall -Wextra -Werror -O2 \
    -Ibuild/stage5/websdr-output/target/usr/include \
    buildroot/external/package/websdr/led-controller.c \
    -Lbuild/stage5/websdr-output/target/usr/lib \
    -Wl,-rpath,/opt/websdr/lib -lgpiod -o build/stage11/led-controller
  ```

- `tools/package_stage11_deploy.py` packages the controller and init script for the existing Stage 11 test bundle. The Buildroot `websdr.mk` installs the same source and SysV scripts into future images.
- The controller holds exclusive ownership of GPIO offsets 15, 37, and 38. Stop `S97leds` before running `tools/led_gpio_probe`; do not run a second GPIO client concurrently. Never use global GPIO numbers or experiment on MIO28–36 (EN1–EN9), NAND, reset, UART, Ethernet, SD, or PL LED pins as generic GPIOs.
