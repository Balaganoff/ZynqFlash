# Загрузка, NAND и хранение данных

## Проверенная конфигурация платы

Observed boot-mode register `0xf800025c = 0x4` означал NAND boot в исследованном сеансе. Цепочка: Zynq BootROM → FSBL → PL configuration из boot image → U-Boot 2022.01 → NAND boot script → Linux zImage + DTB → UBI/UBIFS rootfs. Конкретный bitstream/FSBL порядок зависит от упакованного BOOT image; проверять его надо по соответствующим компонентам, не только по имени файла.

`mtd0`: `0x00000000`, 32 MiB (blocks 0–255), содержит загрузочную цепочку. `mtd1`: `0x02000000`, 233,963,520 bytes (blocks 256–2040), UBI. Tail blocks 2041–2047 не входят в эти MTD ranges и должны сохраняться из-за BBT/factory history.

### Boot script и environment — именно для установленного U-Boot

- boot script page в NAND: offset `0x009c0000`, размер физической записи 2048 bytes.
- Page SHA256: `e57f5f910a9474cb71a4bee378d4c065986526bbf3feca0115a8599b060375d4`.
- Script CRC32: `0x8f4aa3a8`; standalone `boot.scr` SHA256: `a64fdad192c0b57d595e2f513120fb7ac501930f35011eabb1e3b010157983d0`.
- NAND read window reported by script analysis: 256 KiB.
- Primary environment `0x00e00000`, redundant `0x00e40000`, erase size 128 KiB. Эти offset извлечены из установленного бинарника U-Boot 2022.01 и отчёта Stage10; для другой сборки они не действуют автоматически.
- CRC environment был invalid, поэтому observed U-Boot использовал compiled defaults. `saveenv` для Stage10 не требовался.
- Offset 0x009c0000 проверен относительно конкретных областей FSBL/U-Boot/env в [STAGE10_BOOT_SCRIPT.md](../reports/STAGE10_BOOT_SCRIPT.md). Запись boot script page и readback были проверены тогда физически. Не считать рецепт универсальной NAND прошивки.

Параметры ручной U-Boot загрузки из NAND и serial recovery описаны в [RECOVERY_FINAL.md](../reports/RECOVERY_FINAL.md) и [практическая инструкция](RECOVERY.md), [RECOVERY.md](../reports/RECOVERY.md), [NAND_INSTALL.md](../reports/NAND_INSTALL.md). Перед recovery перепроверять фактический prompt, NAND map и текущий hash файлов.

## ECC и BBT

Micron NAND 2 KiB + 64 OOB использует on-die ECC в подтверждённой guarded Linux конфигурации; Linux сообщает strength 4, step 512. U-Boot сообщал 1-bit/2048 mode. Совместимость форматов BootROM/FSBL/U-Boot/Linux нельзя обобщать из того, что однажды загрузился образ. Linux ECC read, raw/OOB read, U-Boot page access и BootROM boot format имеют разные алгоритмы и эффекты. Источники/доказательства и точные caveats — в [ECC_FINAL.md](../reports/ECC_FINAL.md) и [BBT_FINAL.md](../reports/BBT_FINAL.md).

Обе full raw+OOB captures: 276,824,064 bytes each. SHA256:

- `924ad1a07e7e241713b7b311b887db4151426821b20b7b9d4c2f538f3c0125a0`
- `973369bc904b238494553f100983e6b548767f434fbf0d00fa34f8cb51a0e1d1`

The pair differs in 63 byte positions. Local checksum validates the captured byte stream, not correct logical ECC decoding or a fully restorable raw image. Historical BBTs: legacy pair blocks 2041/2044 and Linux pair 2046/2047 were found in captures; unguarded Linux boot previously rewrote 2046/2047. Do not use a generic `nandwrite`/OOB recipe or assume `bad_blocks=0` describes factory/legacy state.

UBI geometry measured for the working target: PEB 131072, LEB 126976, min I/O 2048, VID header offset 2048, data offset 4096. This is a property of the tested MTD/kernel stack and image. See [NAND_FINAL_LAYOUT.md](../reports/NAND_FINAL_LAYOUT.md).

## Backup semantics

`backups/2026-11-04/SHA256SUMS` is the manifest for original captures and is not to be overwritten. Other backup directories contain separately dated artifacts. Check each local manifest before using a file. A hash establishes file integrity relative to that manifest, not the correctness of ECC interpretation. Keep a new acquisition in a new, board-instance-bound directory and record acquisition command, channel, ECC/OOB mode, exact range, return code and size. `.partial` capture files must never be promoted if command failed or size differs.

## Recovery

UART/U-Boot console at 115200 8N1 was confirmed. Automatic no-SD NAND boot was physically confirmed. Recovery from a corrupted FSBL via SD Boot or JTAG has **not** been physically certified, and raw backup replay across ECC formats is not established. A recovery procedure must preserve the original mtd0 and tail BBT blocks; stop if U-Boot prompt, NAND geometry, boot image ECC expectations or verified backup are unavailable. Follow [RECOVERY_FINAL.md](../reports/RECOVERY_FINAL.md) и [практическая инструкция](RECOVERY.md), which explicitly labels theoretical steps.
