# Stage 12 — ZynqFlash source import and CI

## GitHub repository

- Repository: `Balaganoff/ZynqFlash`; API reports `visibility=private`.
- Existing history was preserved. The import was a fast-forward from `23028bf82161cacfbac914745b626424af58a060` to `06251fc7305556202c8e0e930c479f6e111c9351`.
- Imported package, tests, board profile, examples, packaging metadata, CI workflow, `DEVICE.md`, `REPORT.md`, and the Markdown project history/reports. No build outputs, raw NAND/SD captures, runtime configuration, SSH keys, or local logs were included.
- Local wheel SHA256 rechecked: `e1c9451861f456f525e5471150d9ae6075fc61f9e39dda54082cc6423298ac69` (22,073 bytes).

## Verification

- Local ZynqFlash tests: 11/11 pass.
- Local project suite: 24/24 pass; service mock test and shell syntax check pass.
- GitHub Actions was added for Python 3.10 and 3.12. Initial run `42376588361` failed in both matrix entries because the canonical profile at `profiles/antminer-s9-xc7010-v1.2.json` had not been included in the import. All other tests in those runs passed. The profile is now being added to the repository; the follow-up CI result must be recorded after that commit.

## Release boundary

Source and release notes identify version 0.1.0 and the wheel checksum. This version does **not** implement physical NAND writes, live raw+OOB acquisition, hardware UART control, or `flash --apply`; the physical engine remains intentionally unimplemented. The available GitHub integration exposes repository file/commit/ref updates and workflow reads, but no release or tag creation operation, so a formal GitHub Release/tag could not be published in this pass.
