# ZynqFlash contribution guidance

ZynqFlash is a community project for installing and recovering Linux/SDR on Antminer S9 Zynq-7010 control boards.

- Keep both supported DDR configurations (512 MiB and 1 GiB) and the existing NAND profiles compatible.
- Never assume that board revision alone establishes DDR, bootloader or NAND compatibility. Verify before writing.
- Preserve NAND backup, verification and recovery functionality. Destructive operations must require explicit confirmation.
- Do not commit credentials, private keys, individual device identifiers, internal IP addresses, user NAND dumps, SD backups or local test logs.
- Do not represent historical bench results as universal hardware guarantees.
- Credit the original authors of eRadioSDR, Linux, U-Boot, Buildroot and other upstream components; preserve applicable license notices and source obligations.
- Keep CI tests working and document material changes in English and Russian where applicable.
