#!/usr/bin/env sh
set -eu

# Local interface inventory; no network scan.
zynqflash detect

# Explicit read-only SSH inventory. Strict known_hosts verification remains enabled.
# Replace host only after independently verifying its host key.
# zynqflash inspect --host root@192.168.1.53 --output reports/diagnostics/current.json

# Package known, reviewed local artifacts into a NEW directory.
# zynqflash package --output /tmp/s9-package \
#   --component rootfs.ubi=images/stage7/buildroot-ubi.img
# zynqflash verify /tmp/s9-package
# zynqflash flash --package /tmp/s9-package --component rootfs.ubi \
#   --engine ubi --target mtd1:rootfs
# `flash` only prints a plan; physical write support is not present.
