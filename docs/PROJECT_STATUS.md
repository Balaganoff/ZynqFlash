# ZynqFlash — current status / Текущее состояние

Updated / Обновлено: 2026-12-11.

## Published installer / Опубликованный установщик

The current download is [Installer 1.0.1](https://github.com/Balaganoff/ZynqFlash/releases/tag/v1.0.1), the user-tested universal SD image with the unknown NAND boot-chain fingerprint fix. Existing Linux + SDR and Linux + Developer payloads are unchanged. Installation, backups, recovery and NAND readback are implemented; the early 0.1.0 statement that flashing was unavailable is historical.

Актуальная загрузка — Installer 1.0.1. Инструкции: [README RU](../README.ru.md), [установка и сборка](SD_INSTALLER_1.0.md), [восстановление](RECOVERY.md).

## Unreleased work / Ещё не включено в установочный образ

- **MAC:** automatic unique MAC provisioning is not included in image 1.0.1. The [manual UART workaround](MAC_ADDRESS_WORKAROUND.md) was verified at runtime on one V1.3 board, including a new DHCP lease. Whole-board reboot persistence after the workaround has not yet been tested.
- **A2/C2:** source, tests and sanitized measurements are preserved in [stage16-audio-a2](https://github.com/Balaganoff/ZynqFlash/tree/stage16-audio-a2). C2 was installed persistently on the owner's board and its browser FIR was verified after a WebSDR service restart. This is not a rebuilt public installer. Follow the [receiver handoff](https://github.com/Balaganoff/ZynqFlash/blob/stage16-audio-a2/reports/RECEIVER_C_HANDOFF.md).
- **Open checks:** full cold start of C2; persistence of the MAC workaround after reboot; first WebSocket closure after boot; unresolved RF differences in the A/A2/C comparison. Offline CI does not qualify boards or RF.

Автоматический уникальный MAC и браузерные исправления A2/C2 пока не включены в опубликованный образ. Рабочую плату владелец использует с C2. Новая сборка и новые аппаратные проверки требуют отдельного этапа.

## Repository / Репозиторий

- `main`: published installer source and current user documentation.
- `stage16-audio-a2`: preserved A2/C2 implementation and bench handoff.
- Completed branch histories remain in Git. Superseded branch refs and obsolete release downloads are removed during housekeeping. See the [cleanup record](REPOSITORY_CLEANUP_20261211.md).
- Offline CI remains enabled. SD and SDR builds remain manually available; new build artifacts are retained for seven days.

Engineering evidence for NAND/ECC/BBT, recovery, hardware profiles and upstream provenance remains in `reports/`, [HARDWARE.md](HARDWARE.md), [BOOT_STORAGE.md](BOOT_STORAGE.md) and [UPSTREAM.md](UPSTREAM.md). Dated bench reports describe their original conditions, not every supported board.
