# Указатель технических отчётов

Полная сводная документация находится в [docs/](docs/). Выполненные работы и проверки ZynqFlash: [PROJECT_DOCUMENTATION_ZYNQFLASH.md](reports/PROJECT_DOCUMENTATION_ZYNQFLASH.md).

## Исследование платформы

- [Первичный аудит](reports/INITIAL_AUDIT.md)
- [История и источники](docs/PROJECT_HISTORY.md)
- [Аппаратная карта](docs/HARDWARE.md)
- [Архитектура](reports/ARCHITECTURE.md)

## NAND и загрузка

- [ECC final](reports/ECC_FINAL.md)
- [BBT final](reports/BBT_FINAL.md)
- [Анализ 63 различий](reports/NAND_DIFFS_STAGE2.md)
- [NAND layout](reports/NAND_FINAL_LAYOUT.md)
- [Recovery final](reports/RECOVERY_FINAL.md)
- [Практическое восстановление](docs/RECOVERY.md)
- [NAND install history](reports/NAND_INSTALL.md)
- [Stage10 boot script](reports/STAGE10_BOOT_SCRIPT.md)
- [Сводка загрузки и хранения](docs/BOOT_STORAGE.md)

## Buildroot, FPGA и SDR

- [Buildroot Stage2](reports/BUILDROOT_STAGE2.md)
- [RAM boot](reports/PHYSICAL_RAM_BOOT.md)
- [Физическая RAM-проверка](reports/PHYSICAL_RAM_TEST.md)
- [SDRDMA research](reports/SDRDMA_RESEARCH.md)
- [SDRDMA physical test](reports/SDRDMA_PHYSICAL_TEST.md)
- [eRadioSDR](reports/STAGE11_WEBSDR.md)
- [Stage11.2](reports/STAGE11_2.md)
- [LED hardware](reports/STAGE11_3_LED_HARDWARE.md)

## ZynqFlash

См. [docs/ZYNQFLASH.md](docs/ZYNQFLASH.md), исходники `zynqflash/`, профиль `profiles/antminer-s9-xc7010-v1.2.json`, тесты `tests/test_zynqflash.py`. Текущая реализация не программирует устройство.

## Stage 12 — WebSDR runtime profiles

The current physical NAND Buildroot now has a root-only profile selector. `sdr` runs the original WebSDR with `WEBSDR_TEST_SOURCE=1` (software-generated test path, no ADC/RF); `diagnostic` leaves network/SSH/LED services running and stops WebSDR. `analyzer`, `transceiver`, and `home` are visible but correctly refuse activation until required software or hardware exists. Physical switching and HTTP recovery were verified. See [Stage 12 profile report](reports/STAGE12_WEBSDR_PROFILES.md).

## Stage 12 — ZynqFlash and CI

The source import and private repository publication are documented in [Stage 12 ZynqFlash report](reports/STAGE12_ZYNQFLASH_RELEASE.md). GitHub Actions ultimately passed on Python 3.10 and 3.12 after importing both canonical and packaged board-profile JSON files.
