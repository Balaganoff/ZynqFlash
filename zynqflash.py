#!/usr/bin/env python3
"""Run ZynqFlash from its source checkout without installing the package."""
from zynqflash.cli import main

if __name__ == '__main__':
    raise SystemExit(main())
