# ZynqFlash 0.1.0 — release notes

First imported source release for the private `Balaganoff/ZynqFlash` repository.

## Included

- Python 3 CLI, package metadata, profile for Antminer S9 XC7010 V1.2.
- Local tty listing and explicit SSH identity query with strict known-host checking.
- Fixed read-only SSH inventory, local acquired-artifact backup bundling, profile-bound firmware packaging and SHA256 verification.
- UBI dry-run geometry/header validation and detailed non-writing recovery plan.
- FakeUart protocol fixture and offline unit tests.

## Explicitly unavailable

No live NAND capture, hardware UART command executor, NAND/SD write adapter, or `flash --apply` implementation is included. Hardware values in the board profile are reference-specific, and ECC/BBT/recovery caveats remain. Do not infer physical compatibility from the unit tests or dry-run output.

## Local artifact reference

Wheel SHA256: `e1c9451861f456f525e5471150d9ae6075fc61f9e39dda54082cc6423298ac69`.

The wheel was built from the local 0.1.0 source and its extracted module CLI was smoke-tested. `python -m pip` was unavailable in the development host, so pip installation itself was not exercised there.
