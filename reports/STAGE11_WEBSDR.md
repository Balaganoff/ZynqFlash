# Stage 11 — eRadioSDR physical WebSDR status

Date: 2026-11-07. Physical board `root@192.168.1.53`; no SD card inserted.

## Application architecture and test mode

The pinned OpenZynqSDR application (`research/stage5/OpenZynqSDRApp-upstream`,
commit `ba5c15b0b90769ebef9562bc251f3f947fab6b32`) is an integrated C++ server.
It embeds the original upstream Kiwi/Web-888-derived frontend, serves it with
the in-tree Mongoose HTTP/WebSocket transport, and uses port 8073. The physical
deployment uses the original UI and protocol, not a replacement demo page.

`WEBSDR_TEST_SOURCE=1` enables generated, labeled synthetic IQ/waterfall data,
suppresses hardware control writes, and skips the unavailable SDRDMA/ADC path.
This proves software behavior only; no RF/ADC capability is implied.

## Physical observations

- Manual launch on the NAND Buildroot board succeeded with the private runtime
  library path (`LD_LIBRARY_PATH=/opt/websdr/lib:/usr/lib:/lib`).
- HTTP port 8073 returned 200 for `/`; all 22 assets parsed from the landing
  page returned HTTP 200 with expected content types.
- Selenium/Firefox on the workstation rendered the original OpenZynqSDR UI
  (`document.readyState=complete`, title `OpenZynqSDR`); no browser resource
  failures were observed during page load.
- Browser-driven WebSocket connections for sound and waterfall reached OPEN;
  a separate Node client received binary data after the application protocol
  handshake.
- The backend then terminated when stream/client setup proceeded. Board
  process/socket checks confirmed it was no longer running, and core dumps were
  produced. Thus the HTTP/UI/initial WebSocket path works, but sustained browser
  operation and receiver controls are **not passed**.
- GDB inspection of a captured ARM core showed SIGSEGV at PC 0, with LR inside
  libunwind's `_ULarm_get_elf_filename_by_ip`. Custom thread stacks make the
  backtrace unreliable; this is evidence of where the failure surfaced, not a
  proven root cause.
- The final test binary omits libunwind from its dynamic dependencies and skips
  the upstream unwinder only in synthetic test mode. Across subsequent browser
  tests and a NAND reboot, the earlier crash was not reproduced. This isolates
  the suspected failure path but does not prove the original crash's root cause.
- The original top time-display label now reads `SOFTWARE TEST SOURCE - NO
  ADC/RF` in this test deployment. Browser `document.body.innerText` confirmed
  the label is present.
- In Firefox, the original frequency field changed from 5000.000 to 5001.000;
  the application's frontend state changed `freq_car_Hz` to 5001000. Clicking
  the existing USB mode control changed `cur_mode` from `lsb` to `usb`. Both
  SND/WF WebSockets stayed OPEN. This verifies frontend state/control handling
  in test mode, not RF tuning or hardware control (those writes are suppressed).
- The log contains `FSK: open failed` and `NAVTEX: open failed` because their
  optional sample files are absent. It also reports a failed external PSK
  Reporter lookup and uses a backup address. The main application remains
  running; these warnings do not prevent HTTP/WebSocket setup.

## Remaining checks

Filter, volume, bookmarks/profiles, and longer-duration stability are not yet
verified. The test-source setting in `/etc/websdr/websdr.json` has SHA256
`fcf7536d31bfd0b0e76360a1cf7c301ba518c8c62e39ea13aecde85d11f0b8b4`; the file
was re-read on app restart and remained identical after system reboot. The init
supervisor launched the app after reboot and HTTP 8073 plus browser WebSockets
were rechecked. The expected software-only behavior is established; real RF,
ADC/IQ, audio quality, and true waterfall remain out of scope until hardware is
connected.

Post-reboot browser observations are preserved in
`logs/stage11-browser-post-reboot.json`; screenshot:
`logs/stage11-browser-post-reboot.png`.

## Stage 11.2 addendum

The later Stage 11.2 work exercised frequency, mode, passband, volume, waterfall-floor, bookmark persistence, admin setting persistence, multi-client reconnect, five-minute streams, and supervisor restart. It also fixed local-admin startup ordering: test-mode local interface discovery is retained, and `S98websdr` now waits up to 30 seconds for DHCP before application startup. Post-reboot `/admin` and all 37 referenced script assets returned HTTP 200; see `reports/STAGE11_2.md` for evidence and the remaining browser-after-cold-boot verification gap. Earlier “Remaining checks” in this file are superseded by the Stage 11.2 results.
