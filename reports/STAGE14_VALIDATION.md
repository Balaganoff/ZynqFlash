# Stage 14 final report — 2026-11-10

ZynqFlash 0.3.0 has physically installed both Linux and SDR Receiver on
experimental V1.3. Linux cold boot without SD passed. SDR installation, NAND
reboots, HTTP/WebSocket, saved configuration and real SSH snapshot recovery
passed. **Final SDR cold boot without SD passed on 2026-11-10.**
Physical acceptance and publication are complete. ZynqFlash 0.3.0 is released.

## Physical sequence and results

| Test | Result | Local evidence |
| --- | --- | --- |
| Complete V1.3 ECC-aware main+OOB backup, physical bad-block map, SHA256 | passed; all 256 MiB exposed, zero bad markers | backups/stage14/pre-linux-retry and subsequent transaction backups |
| Linux NAND root/kernel/DTB installation through new flash engine | passed; slot and logical UBIFS readback | logs/stage14-linux-flash.jsonl |
| Linux automatic NAND reboot, no SD | passed; SSH, no SDR binary | logs/stage14-linux-nand-boot.bin, linux-runtime.json |
| Linux cold power cycle, no SD | passed; FSBL NAND, BOOT_MODE=4, UBIFS /, no mmcblk | logs/stage14-linux-cold-boot.bin, linux-cold-runtime.json |
| Linux saved user configuration after cold boot | passed | logs/stage14-linux-cold-persistence.txt |
| Apply V1.2 package to V1.3 | refused on measured RAM, before backup/write | logs/stage14-wrong-profile.txt |
| Automatic BusyBox PID 1 re-exec into RAM, unmount old UBIFS, detach UBI | passed for Linux→SDR and SDR→recovery | UART trace and transaction backups marked consistent |
| SDR installation through flash engine | passed; kernel, DTB, UBIFS readback hashes match | logs/stage14-sdr-flash.jsonl |
| SDR automatic NAND boot and SSH | passed without SD | logs/stage14-sdr-install-boot.bin, sdr-runtime.json |
| HTTP / and /admin | 200 | runtime verification JSON |
| SND, waterfall W/F and admin WebSocket | 101 with verified RFC 6455 accept | runtime verification JSON |
| Save receiver name through original admin WebSocket save_cfg protocol | passed; retained across a proven reboot; original name restored through same API | logs/stage14-sdr-reboot-persistence.json, admin-config-restore.txt |
| Diagnostic/SDR selection | Diagnostic stops app but keeps SSH; SDR restores HTTP/WebSocket | logs/stage14-sdr-profiles.json |
| Runtime verify under Diagnostic | succeeds and checks app stopped, without requiring intentionally stopped HTTP | logs/stage14-final-diagnostic-verify.json |
| Real recovery from checked Linux snapshot | full ECC-aware root and boot slots read back correctly; Linux NAND boot, SSH, user probe passed | logs/stage14-recover-linux.jsonl, recovered-linux-runtime.json |
| Reinstall SDR after recovery | passed; final SDR system running | logs/stage14-sdr-final-flash.jsonl, sdr-final-runtime.json |
| Preserve original boot chain/environment and BBT | exact ECC-aware main+OOB comparison passed after all operations | logs/stage14-final-preserved-regions.json |
| Final SDR cold power cycle without SD | passed 2026-11-10 | logs/stage14-sdr-final-cold-boot-20261110.bin and sdr-cold-runtime-20261110.json |

The protected prefix [0,0x01020000) and entire tail [0x0fe00000,0x10000000)
matched Stage 13 captures including OOB. These are ECC-aware read semantics,
not a claim about uncorrected raw chip-state equality. FSBL, FPGA partition,
U-Boot, environment and BBT were not rewritten by this installer/recovery test.
All four MTD ECC-failure counters were zero at final health inspection.
UBI reported zero bad/corrupted PEBs and 40 reserved bad-PEB-handling blocks.

## Current board state

V1.3 is left **running SDR** at 192.168.1.55, HTTP 8073, active profile sdr.
It is not powered off. SSH and UART work. SOFTWARE TEST SOURCE is active
(WEBSDR_TEST_SOURCE=1); ADC/RF reception remains unverified. The original
receiver name was restored after the WebSocket persistence test. The generic
Linux user probe survived conversion, recovery and return to SDR.
The final cold test completed on 2026-11-10. No further restart is required
for Stage 14 acceptance.

## Software and publication

All four V1.2/V1.3 Linux/SDR packages built and passed manifest verification.
The build matrix distinguishes freshly built artifacts from exact packages
physically flashed. User data, snapshots, NAND/SD dumps, keys and firmware
binaries remain local and are excluded from source publication.

Source is published privately on main at commit
40d4907260b6a0e4b6d2d5fc68b4ad0d7a7a194a, tagged v0.3.0.
Release: https://github.com/Balaganoff/ZynqFlash/releases/tag/v0.3.0
Final CI: https://github.com/Balaganoff/ZynqFlash/actions/runs/42751081806
Python 3.10 and 3.12 jobs, package installation, offline tests and the
stable release job all passed. The release is published, not a draft.
Local regression suites now contain 16 legacy and 11 Stage 14 tests.
The manual admin persistence probe is tools/test_stage14_admin_persistence.py;
its full configuration snapshot is private, ignored and never included here.
Stable publication is gated by reports/STAGE14_RELEASE_GATE.json and passing
main CI. Both mandatory final cold and complete flags are now true.

## Explicit qualification limits

V1.2 was never modified. A read-only SSH inspection attempt returned no route
to host. Its profile/build support is implemented, but Stage 14 writes and
recovery are physically tested only on V1.3. The tested recovery is SSH RAM
snapshot restoration with an unchanged zero-bad-block map; it is not full
BootROM/FSBL/U-Boot replacement recovery. Newly generated SD/UART RAM recovery
FITs and bad-block relocation recovery are not physically qualified. LED
service runs; V1.3 visual LED mapping and real RF/ADC are not claimed.


## Final cold acceptance — 2026-11-10

The owner cycled V1.3 power with SD absent. UART captured FSBL NAND mode,
legacy U-Boot NAND kernel/DTB reads and SDR UBIFS startup. Strict SSH verified
BOOT_MODE=4, no mmcblk device, sdr role, retained original receiver name and
Linux user probe, HTTP main/admin 200 and SND/WF/admin WebSocket 101 with
verified accept. All MTD ECC failure counters were zero.
This supersedes earlier pending-cold-test instructions. Release gate is complete.
RF/ADC, full bootloader replacement and V1.2 physical writes remain unclaimed.
