# Stage 12 — ZynqFlash source import and CI

## GitHub repository

- Repository: `Balaganoff/ZynqFlash`; API reports `visibility=private`.
- Existing history was preserved. The import was a fast-forward from `23028bf82161cacfbac914745b626424af58a060` to `06251fc7305556202c8e0e930c479f6e111c9351`.
- Imported package, tests, board profile, examples, packaging metadata, CI workflow, `DEVICE.md`, `REPORT.md`, and the Markdown project history/reports. No build outputs, raw NAND/SD captures, runtime configuration, SSH keys, or local logs were included.
- Local wheel SHA256 rechecked: `e1c9451861f456f525e5471150d9ae6075fc61f9e39dda54082cc6423298ac69` (22,073 bytes).

## Verification

- Local ZynqFlash tests: 11/11 pass.
- Local project suite: 24/24 pass; service mock test and shell syntax check pass.
- GitHub Actions was added for Python 3.10 and 3.12. Initial run `42376588361` failed because the packaged profile copy `zynqflash/data/antminer-s9-xc7010-v1.2.json` was missing. Adding the canonical `profiles/` copy alone did not fix run `42376670657`; its failure log identified the same missing packaged copy. The package data was added in commit `a671e5eb0b99d66d6fa73aaac363d1898a06ebd4`; workflow run `42376744230` then passed both Python 3.10 and 3.12 jobs, including package installation, all 11 tests, and the CLI entry-point check.

## Release boundary

Source and release notes identify version 0.1.0 and the wheel checksum. This version does **not** implement physical NAND writes, live raw+OOB acquisition, hardware UART control, or `flash --apply`; the physical engine remains intentionally unimplemented. The available GitHub integration exposes repository file/commit/ref updates and workflow reads, but no release or tag creation operation, so a formal GitHub Release/tag could not be published in this pass.
