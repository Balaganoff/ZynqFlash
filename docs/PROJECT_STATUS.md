# ZynqFlash project status

Updated 2026-11-07 from the local project reports and a strict-host-key, read-only SSH audit of the reference board.

## Reference board

- Antminer S9 control board, XC7010 / Zynq-7010; board profile `antminer-s9-xc7010-v1.2`.
- Buildroot Linux 5.15.36 starts from NAND UBIFS; SD was absent during this audit.
- Ethernet and key-only Dropbear SSH work. Password login is disabled by `dropbear -s`.
- WebSDR process and LED controller were running. HTTP root and `/admin` returned 200.
- WebSDR is explicitly started with `WEBSDR_TEST_SOURCE=1`. No physical ADC/RF/TX path is claimed.
- FPGA manager state was `operating`; that does not identify the live bitstream or validate a radio interface.

The detailed project hardware/storage/boot history remains in `HARDWARE.md`, `BOOT_STORAGE.md`, `RECOVERY.md`, and `PROJECT_HISTORY.md`. Stage reports are retained alongside this documentation. The root source workspace itself did not have Git metadata; upstream components have their own pinned Git revisions.

## ZynqFlash 0.1.0

- Python CLI and board profile are present; wheel SHA256 is `e1c9451861f456f525e5471150d9ae6075fc61f9e39dda54082cc6423298ac69`.
- Offline source tests pass; GitHub Actions run 3 passed on Python 3.10 and 3.12. The wheel can be built and its module CLI smoke-tested.
- `detect`, strict read-only `inspect`, existing-artifact backup packaging, local Buildroot command planning, firmware packaging/verification, reports and recovery outline are implemented.
- UBI dry-run checks include EC header CRC, PEB size/alignment and VID/data offsets.
- `flash --apply` is deliberately unavailable. No physical write engine or live raw+OOB NAND acquisition is present.
- FakeUart is an offline transcript fixture, not hardware UART control.

The private GitHub repository is `Balaganoff/ZynqFlash`; source/history import head is `a671e5eb0b99d66d6fa73aaac363d1898a06ebd4` (CI green). A formal Release/tag remains unpublished because the available GitHub API integration cannot create releases/tags. Raw NAND/SD captures, application configuration, SSH credentials and host private keys do not belong in source control.

## Role selector on the reference Buildroot system

The runtime role manager supports `sdr` (original WebSDR in explicit synthetic test mode) and `diagnostic` (base services with WebSDR stopped). `analyzer`, `transceiver` and `home` remain visible but blocked until their software/data or hardware prerequisites are installed. Physical transitions diagnostic → SDR were verified without reboot or media/FPGA changes; tests and evidence are in `reports/STAGE12_WEBSDR_PROFILES.md`.

## Verification scope

CI runs only offline ZynqFlash unit tests on Python 3.10 and 3.12. A passing CI run cannot certify a target board, NAND ECC/BBT, FPGA ABI or recovery path. No board flash test is part of CI.

## Stage 13 V1.3 discovery branch

A separate `feature/xc7010-v1.3-hardware` branch was created for the second board. The V1.3 profile is intentionally `discovery-only`, contains only user-reported model/SoC/512 MiB/SD-boot facts, and is rejected by operational profile loading. The supplied `.55` host key differs from the trusted known_hosts value and UART asks for a password not found in project configs. No V1.3 access, backup, or storage change has been claimed. See `reports/STAGE13_HARDWARE_AUDIT.md`.

Stage 13 access update: one user-supplied root credential attempt over UART returned to the password prompt. It was not retried or logged. SSH known_hosts was not modified.
