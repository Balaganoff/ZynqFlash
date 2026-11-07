# ZynqFlash

Private host-side toolkit for documenting, inspecting, backing up, packaging, and eventually flashing Zynq-7000 based boards.

The first reference target is the Antminer S9 control board (XC7010 / Zynq-7010). The project is intended to grow through explicit board profiles; NAND geometry, ECC, BBT, boot offsets, and recovery procedures must never be assumed universal across boards.

## Current status

This repository is being initialized from the existing local ZynqFlash 0.1.0 work. The original source tree and built wheel currently remain in the user's workstation at `~/projects/websdr-buildroot`; they have **not yet been imported into this repository**.

According to the recorded 2026-11-07 build report, the local implementation includes:

- CLI commands: `detect`, `inspect`, `backup`, `build`, `package`, `flash`, `verify`, `recover`, `report`, `menu`;
- profile: `antminer-s9-xc7010-v1.2`;
- firmware package manifest and SHA-256 verification;
- dry-run validation for target size, erase alignment, and UBI EC header/CRC, PEB alignment, VID/data offsets;
- strict SSH known-host checking;
- 19 passing offline tests.

Important limitations of that recorded version:

- physical write engine is deliberately disabled; `flash --apply` refuses before device access;
- live NAND raw+OOB acquisition is not implemented;
- hardware UART/U-Boot recovery is not implemented; FakeUart is a test fixture;
- board family detection over SSH is heuristic; PCB revision needs independent confirmation;
- passing offline tests and dry-run do not certify NAND ECC/BBT compatibility or a physical recovery path.

See [project status](docs/PROJECT_STATUS.md) before using any command against hardware.

## Safety principles

1. Read-only inspection and backup are separate from destructive operations.
2. No physical write is enabled until the board profile and write path have hardware-specific qualification.
3. Every firmware package must carry a manifest and SHA-256 checksums.
4. Every write plan must state the exact device, offset, length, erase geometry, ECC mode, bad-block policy, and verification method.
5. Never infer NAND layout or ECC from another board revision.
6. Preserve a verified recovery route before changing boot-critical storage.

## Development

The original local project report records a Python 3 package and wheel:

- `zynqflash-0.1.0-py3-none-any.whl`
- SHA-256: `e1c9451861f456f525e5471150d9ae6075fc61f9e39dda54082cc6423298ac69`
- 19 offline tests passed.

These are reported local results, not CI results for this GitHub repository. The source tree, tests, profile JSON, and wheel must be imported and rerun here before publishing a GitHub release.

## Repository layout (target)

```
docs/          design, hardware notes, recovery procedures, status
profiles/      versioned board profiles
zynqflash/     Python package and CLI
tests/         offline tests and hardware fakes
firmware/      package layout and manifests (no proprietary images committed)
examples/      safe command examples
```

## Security

This repository is private. Do not commit SSH private keys, passwords, host private keys, access tokens, or unredacted device backups. Treat NAND dumps and firmware containing credentials as sensitive artifacts.
