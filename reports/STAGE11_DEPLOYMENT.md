# Stage 11 — physical deployment status

Date: 2026-11-07. Target: NAND Buildroot on `192.168.1.53`; SD absent.

## Access and safety state

The SSH host ED25519 key was independently verified from the UART login using
`dropbearkey -y`; fingerprint was
`SHA256:fYwOPvquZexmRSLy62dM7YWSdGIZ+iWptMaJ/ALcK4k`. Strict SSH host checking
works for `192.168.1.53`. No password reset/bypass was used. Project helper
`tools/sshctl.sh` still targets the obsolete `.59` address; use the verified
`.53` target until that helper is corrected.

Configuration backups and hashes are documented in `STAGE11_AUDIT.md`. The
application bundle was installed under `/usr/bin`, `/opt/websdr`, and
`/srv/websdr`; UBIFS had 149.8 MiB free in the latest read-only check. The
original init script is disabled as `/etc/init.d/S98websdr.disabled`.

## Manual run and test evidence

The final deployed binary hash is
`9d7a73c17c1fe126d095163c7dce1c3f94393107c7f6598fbee0f125ab616ba9` (board
`sha256sum` matched). It launched manually with
`LD_LIBRARY_PATH=/opt/websdr/lib:/usr/lib:/lib` and
`WEBSDR_TEST_SOURCE=1`. HTTP, original frontend asset delivery, and initial
WebSocket setup worked, but the backend crashed during stream setup; details
are in `STAGE11_WEBSDR.md`. That binary is no longer running.

The initial libunwind-linked executable crashed during stream startup. The
final test-mode build removed the unwind dependency, passed ELF closure checks,
and was hash-verified on the board. The crash has not recurred during the
following repeated Firefox stream sessions; no test core dumps were enabled.

## Not yet done

- Filter, volume, and bookmarks/profile checks remain to be done.

## Reboot/autostart result

`/etc/init.d/S98websdr.disabled` was enabled as `/etc/init.d/S98websdr` and
started successfully under the BusyBox/SysV init order. The supervisor started
`/usr/bin/websdr.bin -log` with `WEBSDR_TEST_SOURCE=1`; before reboot it served
HTTP 200 on port 8073. A reboot was captured in
`logs/stage11-autostart-reboot-uart.bin`. UART showed FSBL NAND boot and Linux
UBI/UBIFS root. After reboot, no `/dev/mmcblk0` existed, root was `ubi0:rootfs`,
the supervisor and app ran, SSH returned, and HTTP 8073 returned 200. Firefox
again rendered the original page; SND and W/F WebSockets were OPEN, the test
label was visible, and there were zero failed page resources.

The final app bundle archive is `build/stage11/deploy/websdr-stage11-test-source.tar.gz`,
SHA256 `4becaa2e9445cfca84f004134c77a2ba7caddddcec95962df273ee6801a06890`.
Final binary SHA256 on both host and board is
`9d7a73c17c1fe126d095163c7dce1c3f94393107c7f6598fbee0f125ab616ba9`.
The deployed test config SHA256 on board after reboot is
`fcf7536d31bfd0b0e76360a1cf7c301ba518c8c62e39ea13aecde85d11f0b8b4`.
The final archive was uploaded to `/tmp`, checked there against the host SHA256
`4becaa2e9445cfca84f004134c77a2ba7caddddcec95962df273ee6801a06890`, then
removed from tmpfs after verification.

No NAND raw/MTD programming, bootloader/environment change, or FPGA
reconfiguration occurred. SD stayed absent. Linux reports `MemTotal=1026248 kB`
and two CPUs after reboot; the UART U-Boot banner reported 512 MiB, a discrepancy
that remains open and is recorded in `STAGE11_AUDIT.md`.
