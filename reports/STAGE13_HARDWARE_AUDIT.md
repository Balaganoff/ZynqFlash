# Stage 13 — V1.3 hardware audit (initial)

Date: 2026-11-07. Target as supplied by the user: `root@192.168.1.55`; UART candidate `/dev/ttyUSB0`, 115200 8N1. This is an access audit only; no media or board state was changed.

## Evidence classes

### User-reported, not independently confirmed

- Antminer S9 Control Board revision V1.3, Zynq-7010 / XC7Z010.
- 512 MiB RAM.
- Currently booted from SD; BOOT_MODE jumper is in its SD position.
- SSH is said to be connected.

These values are represented in `profiles/antminer-s9-xc7010-v1.3.json` with qualification `discovery-only`. ZynqFlash rejects it for inspection, packaging and flash planning until hardware facts are confirmed.

### Measured in this access attempt

- `.55` has an ED25519 key in the existing known_hosts entry: `SHA256:lDbP4BZnzlsqmJp05WSr4cseNsJK8ltrSqkoJD7IDAE`.
- A strict, batch-only SSH command was rejected because the server presented `SHA256:Qn+JjmZv81hi0pMTq8ThjeQdAiT8astkcb0HKqVRmfU`. That value matches a separate `.58` known_hosts entry; it was not accepted for `.55` and no SSH command ran.
- No process held `/dev/ttyUSB0`. A passive 115200-baud read got no bytes. After sending a single CR byte, the console returned `Password:`. No password was present in the searched project documentation or Buildroot external configuration. No password guessing or authentication bypass was attempted.
- UART capture: `logs/stage13-v13-uart-initial.bin`, 15 bytes, SHA256 `9e596abec2371fe77aee597cea8939089bd2dc2b6a37b8a0126609e81f50dc6b`.
- Sanitized access record: `logs/stage13-access-check.txt`, SHA256 `b526aade23218db271ae1290062dd06d6e7a91a0882a2d381c99b86d8c86c016`.

### Not measured / not verified

No authenticated SSH session or UART shell was obtained. Thus U-Boot/FSBL versions, BOOT_MODE register, `bdinfo`, environment, DDR map, NAND model/geometry/ECC/BBT/bad blocks, MTD/UBI, SD partition/filesystem contents, kernel config/drivers, device tree, Ethernet/USB/GPIO, FPGA identity and eRadioSDR runtime remain unknown for V1.3. No V1.3 backup has been acquired or hashed; empty destination directories exist under `backups/antminer-s9-v1.3/{nand,sd}`. The known V1.2 images are not evidence or backups of V1.3.

## Comparison with reference V1.2

V1.2 at `192.168.1.53` was not contacted or changed in this stage. Its reports describe a different board instance with a 1 GiB Linux memory view and its own NAND/UBI configuration. No V1.2 NAND, ECC, boot offsets, Device Tree or GPIO details are copied into the V1.3 discovery profile.

## State and recovery

The BOOT_MODE jumper, NAND, SD, FPGA, U-Boot environment and Linux configuration were not changed. There was no reboot. The existing SD boot path is untouched. The UART password and the changed SSH host identity must be resolved through a trusted credential/key-verification path before hardware inventory or backups can proceed. Until then, no destructive operation is possible or justified.

## Next actions after authenticated access

1. Verify the presented `.55` host key against the ED25519 key read from the target by authenticated UART or another trusted source; only then install a per-host known_hosts entry.
2. Use the documented normal account and sudo path; do not try guessed passwords.
3. Capture read-only SSH inventory, U-Boot console facts, memory/storage maps and source/config versions.
4. Acquire full V1.3 SD image and NAND main+OOB captures to the dedicated backup directories, independently hash, record ECC mode and repeat-read consistency.
5. Reconcile bad-block/BBT maps and validate a recovery path before any write or format.
6. Qualify the V1.3 profile from measured values, then prepare a separate Buildroot configuration and hardware tests.

## Authentication attempt update

One UART authentication attempt was made using the root credential supplied by the user. The console returned to `Password:`; authentication was not established. It was not retried. The credential was supplied through a hidden host-side prompt, was not passed in process arguments, and was not written to the raw UART capture or event log. The current known-host entry remains unchanged and strict SSH remains blocked.
