# Stage 15 validation status

Date: 2026-11-10. This report records physical V1.3 acceptance and remaining
release gaps. It does not claim universal V1.2 factory support or stable 0.4.0.

## Verified

- Restored the SHA-pinned original V1.3 mining NAND through the existing
  0.3 recovery engine and booted its original FSBL/U-Boot, Linux 3.14, UBIFS,
  Angstrom and bmminer. Source dump and extracted user data remain private.
- Independently qualified original U-Boot UART/YMODEM RAM bootstrap and booted
  a host-verified installer without SD.
- Installed Linux and SDR directly to V1.3 NAND from the genuine factory
  environment. The Linux CLI flow required a safe transport handoff after
  factory DHCP changed the target address; it stopped before backup/erase,
  then resumed from factory state after the UART RAM IP was corrected.
- Completed a separate factory-to-SDR installation in one CLI invocation,
  with no SD, supplied package, third-party intermediate system, or prepared
  Buildroot. ZynqFlash generated and used its bundled ready kit.
- Readback and autonomous NAND boot without SD passed. SSH, HTTP `/`, HTTP
  `/admin`, and SND/WF/admin WebSocket handshakes passed. NAND ECC error and
  corrected-bit counts were zero. Original boot prefix and BBT tail matched
  the factory backup including OOB.
- Verified the final SDR kit B image and hardware profile, then used the admin
  WebSocket to restore the original receiver settings after the test-source
  persistence test.
- Ready Linux and SDR kits are delivered in source-controlled, SHA-verified
  chunks. CI assembles and verifies every chunk, full package hashes,
  artifact checksums, profile binding and empty distributed admin credentials.
- A saved Buildroot configuration with Python/MQTT built successfully; Python
  and Mosquitto ARM executables ran under QEMU. This is build validation only.
- Wrong profile, incompatible package identity and protected V1.2 target
  rejection were physically exercised before any NAND write.
- GitHub Actions run
  [42780388176](https://github.com/Balaganoff/ZynqFlash/actions/runs/42780388176)
  passed on Python 3.10 and 3.12 with complete kit-chunk verification.

## Not qualified / release gate

- The final Stage 15 image has not had a new cold power cycle observed. Stage
  14's earlier cold boot is not counted for this image.
- Genuine factory V1.2 bootstrap is unknown: the archived V1.2 BootGen has
  U-Boot 2022.01, and its legacy kernel window in the available forensic read
  has an invalid CRC. Do not assume the V1.3 bootstrap/profile works on V1.2.
  The reference board at 192.168.1.53 remains read-only.
- WSL2 USB/UART hardware flashing is documented but not physically tested.
- Optional Python/MQTT packages have not been installed and exercised on NAND.
- RF/ADC reception and full bootloader replacement recovery remain unverified.

Consequently `reports/STAGE15_RELEASE_GATE.json` keeps `stable_release_allowed`
false. Do not tag 0.4.0 as a universal factory-board installer.

## Private evidence locations

Detailed UART traces, NAND backups, transaction records, access files, and
original rootfs are local and excluded from Git. Relevant paths include
`build/stage15/stock-to-linux/`, `build/stage15/stock-to-sdr/`,
`backups/stage15/`, and `logs/stage15-*.bin`. Never publish these directories.

## Final local verification for this branch update

The workspace passed all 50 Python tests and root/install/recover help checks. The optional Python/MQTT ARM executables ran under QEMU. CI run 42780388176 passed the preceding feature commit on Python 3.10/3.12 and verified every distributed firmware chunk; the documentation and bounded recovery/pipeline maintenance changes in the current branch head passed CI run 42786163650 on Python 3.10 and 3.12.
