# Project status — initial GitHub import

Date: 2026-11-07

## Repository state

This private GitHub repository was created after the local ZynqFlash 0.1.0 implementation had already been developed in:

`~/projects/websdr-buildroot`

The GitHub connector can write repository files, but the workstation's local filesystem is not mounted in this session. Therefore this initial commit records the provenance and technical status; it does not claim to have copied the local Python package, profile, tests, wheel, or complete project documentation.

## Recorded local implementation

Source report: `PROJECT_DOCUMENTATION_ZYNQFLASH.md`, dated 2026-11-07.

Reported files/directories:
- `zynqflash/`
- `profiles/antminer-s9-xc7010-v1.2.json`
- `firmware/`
- `examples/`
- `pyproject.toml`
- offline tests
- `build/zynqflash/dist/zynqflash-0.1.0-py3-none-any.whl`

Reported wheel:
- size: 22,073 bytes
- SHA-256: `e1c9451861f456f525e5471150d9ae6075fc61f9e39dda54082cc6423298ac69`

Reported test result: 19/19 passed locally.

Reported CLI commands:
`detect`, `inspect`, `backup`, `build`, `package`, `flash`, `verify`, `recover`, `report`, `menu`.

## Safety / implementation limits

- `flash` validates a package and produces a dry-run plan.
- The write engine is intentionally disabled; `flash --apply` refuses before device access.
- Live NAND/ECC/BBT raw+OOB acquisition is not implemented.
- UART/U-Boot recovery is not implemented. FakeUart is a test fixture.
- Backup currently packages and validates an existing directory of acquired files; it does not acquire a live NAND backup.
- SSH inspection uses strict known-host checking and a fixed read-only command set.
- UBI validation checks EC magic/CRC, PEB alignment, VID/data offsets, target size and erase alignment; this is not proof of physical ECC compatibility.

## Reference hardware caveats

The recorded XC7010 profile explicitly preserves unresolved/board-specific facts:
- physical board identification V1.2 versus schematic revision V1.0;
- U-Boot reports 512 MiB while Linux reports approximately 1 GiB;
- NAND ECC/BBT and recovery constraints;
- historical NAND layout and U-Boot environment offsets.

Do not promote uncertain observations to universal defaults.

## Next import step

From the workstation, in the existing project directory:

```sh
cd ~/projects/websdr-buildroot
git status --short
git remote -v
```

Review the working tree and ensure no secrets or private raw NAND dumps are staged. Then add this private repository as a remote and push the actual source tree. Do not overwrite or discard the existing local project history or uncommitted work.

The source package and test suite must be imported before this repository can claim to contain ZynqFlash 0.1.0. After import, rerun the full offline test suite and compare the wheel SHA-256 above.
