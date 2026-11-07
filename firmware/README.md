# Firmware package staging

ZynqFlash creates each package in a new/empty directory. Components are explicit `NAME=PATH` arguments; package verification checks profile ID, file size, SHA256 and the SHA256SUMS inventory.

Example names: `BOOT.BIN`, `image.ub`, `boot.scr`, `rootfs.ubi`. Include only files that have a provenance record and are intended for the selected profile. Do not copy a file simply because its filename matches. Buildroot seed UBI, stock FIT, historical bitstream and the currently installed root are different artifacts.

No packages are staged here by default; generated binary packages should live outside the source tree or in the ignored `images/` area with their own immutable manifest. `flash` currently provides dry-run planning only.
