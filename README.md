# ZynqFlash

Private host-side toolkit and laboratory record for Zynq-7000 boards. The first reference profile is Antminer S9 ControlBoard XC7010 V1.2. Board-specific NAND geometry, ECC, BBT, boot offsets and recovery methods must never be inferred for another revision.

## Current state

The companion WebSDR project runs Buildroot from NAND on the reference board without an SD card. Its software WebSDR mode is explicitly marked `WEBSDR_TEST_SOURCE=1`; it provides no claim of physical ADC/RF reception. Runtime profiles `sdr` and `diagnostic` were switched and checked on hardware. Analyzer, transceiver and home profiles remain blocked pending their actual components/hardware. See [project status](docs/PROJECT_STATUS.md) and the chronological evidence in [reports](reports/).

## ZynqFlash 0.1.0

Python 3.10+ CLI for local detection, strict read-only SSH inventory, packaging already-acquired backups, firmware manifest/SHA-256 verification, UBI dry-run planning, and recovery guidance. See [CLI documentation](docs/ZYNQFLASH.md).

Physical write execution, live raw+OOB NAND capture, and hardware UART/U-Boot control are **not implemented**. `flash --apply` deliberately refuses. FakeUart is only a test fixture. Offline test success does not validate ECC, BBT or recovery on hardware.

Install and run:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
zynqflash --help
python -m unittest discover -s tests -p 'test_zynqflash.py' -v
```

## Repository contents

- `zynqflash/`, `profiles/`, `tests/`: package, canonical board profile and offline tests.
- `docs/`, `reports/`: Russian technical history and evidence; confirmed measurements are distinguished from hypotheses.
- `firmware/`, `examples/`: package layout and safe examples.
- `.github/workflows/ci.yml`: offline Python 3.10/3.12 CI.

The reference wheel SHA-256 is recorded in [release notes](docs/RELEASE_0.1.0.md). It is an artifact checksum, not a hardware qualification.

## Safety and privacy

This repository is private. Never commit passwords, SSH/private host keys, access tokens, application secrets, raw NAND/SD captures, or firmware images containing credentials. Preserve a verified recovery path before any future write. Every future write adapter must be board/ECC-specific and include exact geometry, bad-block policy, verified backup provenance, readback verification, and recovery steps.
