# ZynqFlash 0.3.0 — release candidate (pending SDR cold boot)

This release remains 0.3.0.dev0 until the final SDR cold boot without SD is
physically verified. No stable 0.3.0 tag or release has been created.

- Linux and SDR Receiver firmware variants, four revision/variant packages.
- Guided menu and automation CLI; saved Buildroot configuration/menuconfig.
- Independently measured V1.2/V1.3 profiles, explicit profile selection with
  measured SoC/RAM/NAND/ECC/layout checks; incompatible profile refused.
- BusyBox RAM maintenance with PID 1 re-exec, old UBIFS unmount and UBI detach.
- Complete exposed V1.3 ECC-aware main+OOB backup and bad-block/checksum manifests.
- Real NAND kernel/DTB/rootfs writes, slot and logical UBIFS readback, transaction
  logging, preserved boot chain/environment/BBT and checked recovery.
- SDR HTTP/admin/WebSocket verification, persistent settings, SDR/Diagnostic
  profiles, LED service and explicit SOFTWARE TEST SOURCE.

Physical V1.3 validation: Linux flash and cold NAND boot; automatic Linux-to-SDR
installation; SDR NAND reboots; HTTP and SND/waterfall/admin WebSocket; admin
configuration save surviving reboot; Diagnostic/SDR switching; real SSH snapshot
recovery to Linux and subsequent return to SDR. Final SDR cold boot is outstanding.

V1.2 remains a read-only reference. Its installation support is implemented,
but Stage 14 physical writes are verified only on V1.3. BootROM/FSBL/U-Boot
replacement, erased-bootloader recovery, bad-block relocation recovery and
RF/ADC reception are not claimed. Newly generated SD/UART recovery FITs need
separate physical qualification. Build caches/backups and all access keys remain
local; this source release contains no device credentials or user dumps.

CI tests Python 3.10 and 3.12. Stable publication on main is gated on passing
CI, version 0.3.0 and every required physical flag in STAGE14_RELEASE_GATE.json.
