# Документация проекта и ZynqFlash — выполненная работа

Дата: 2026-11-07. В рамках этой работы не подключались к плате по SSH/UART и не выполнялись операции с NAND, SD, U-Boot или FPGA. `zynqflash detect` только перечислил локальные tty (`/dev/ttyUSB0` и by-id); сетевой запрос не запускался.

## Документация

Сводные материалы добавлены в `docs/`:

- `RECOVERY.md` — проверенные точки отката, ручной boot flow и несертифицированные сценарии.
- `PROJECT_HISTORY.md` — хронология из stage reports/logs/artifacts, включая неудачи и неразрешённые детали. Root Git history отсутствует; вложенные исходники идентифицированы конкретными commit.
- `HARDWARE.md` — карта XC7010, разъёмов/интерфейсов и LEDs с источниками и уровнем уверенности.
- `BOOT_STORAGE.md` — NAND layout, ECC/BBT ограничения, boot script/environment и recovery границы.
- `BUILDROOT_WEBSDR.md` — Buildroot, физическая загрузка, eRadioSDR test mode, FPGA/SDRDMA и LED status.
- `ZYNQFLASH.md` — установка и возможности/ограничения CLI.

Главные `README.md`, `DEVICE.md`, `REPORT.md` обновлены. `AGENTS.md` теперь отражает текущую документационную фазу; сохранённые правила будущего WebSDR deployment помечены неактивными для этой задачи. Существующие первичные отчёты и backup captures не переписывались.

## ZynqFlash

Добавлены `zynqflash/`, `profiles/antminer-s9-xc7010-v1.2.json`, `firmware/`, `examples/`, `pyproject.toml` и офлайн-тесты.

CLI содержит `detect`, `inspect`, `backup`, `build`, `package`, `flash`, `verify`, `recover`, `report`, `menu`. SSH использует строгую проверку known_hosts; `inspect` отправляет фиксированный read-only набор. `backup` создаёт instance-bound bundle из существующего каталога уже полученных файлов, проверяя manifest; live NAND/ECC acquisition в инструменте не реализована. `flash` валидирует комплект, target size, erase alignment и для UBI EC magic/CRC, PEB alignment и VID/data offsets, затем печатает план. Write engine отключён, `--apply` завершает команду отказом.

Профиль содержит расхождение ревизии схемы Rev V1.0 и физической идентификации V1.2, конфликт 512 MiB U-Boot против Linux 1 GiB, точную историческую NAND карту, ECC/BBT предупреждения, U-Boot offsets, интерфейсы и статусы recovery. Повторный JSON в wheel сравнивается тестом с каноническим `profiles/` файлом.

Собран wheel:

- `build/zynqflash/dist/zynqflash-0.1.0-py3-none-any.whl`
- размер 22,073 bytes
- SHA256 `e1c9451861f456f525e5471150d9ae6075fc61f9e39dda54082cc6423298ac69`

Wheel извлечён во временный каталог и проверены `python -m zynqflash --version` и `detect`. В системе отсутствует `python3 -m pip`, поэтому `pip install` не запускался. Процедура установки в пользовательский virtualenv приведена в README/docs.

## Проверки

После первоначальной документационной работы выполнена Stage 12 интеграция профилей WebSDR. Актуально: `python3 -m unittest discover -s tests -v`: **24/24 passed**, `python3 -m unittest discover -s tests -p test_zynqflash.py -v`: **11/11 passed**, `sh tests/test_stage11_service.sh`: **PASS**, `sh -n buildroot/external/package/websdr/S98websdr`: **PASS**. Физическое переключение `diagnostic → sdr` прошло; подробности и хэши — в `reports/STAGE12_WEBSDR_PROFILES.md`.

На момент исходной документационной работы команда `python3 -m unittest discover -s tests -v` дала **19/19 passed**, включая прежние NAND/BBT/UBI/UART utility tests и новые ZynqFlash tests:

- geometry, partition bounds/alignment, profile identity binding;
- manifest creation, SHA256 verification and tamper rejection;
- instance-bound backup bundle and tamper rejection;
- UBI dry-run plan, wrong target and oversized-image rejection;
- bad UBI header/offset rejection;
- `--apply` отказ до обращения к устройству;
- FakeUart transcript / U-Boot prompt parser.

Также проверен реальный существующий файл `images/stage7/buildroot-ubi.img`: размер 11,272,192 bytes, SHA256 `1aed8bdb6656ac6d8c5c3119c1d5746e55b57c3b155f6626872e4708ba99804b`; package создан во временном каталоге, `verify` прошёл, dry-run указал mtd1 offset `0x02000000`, capacity 233,963,520 bytes и Linux profile ECC. Этот seed image не равен полной копии текущей NAND rootfs; запись не выполнялась.

Все локальные Markdown links в корневой README/DEVICE/REPORT, docs, firmware, examples проверены: битых путей нет.

## Остаточные ограничения

ZynqFlash пока не снимает полный live raw+OOB NAND backup, не запускает команды на UART/U-Boot и не реализует любой физический flash engine. FakeUart — тестовая фикстура, не hardware driver. Board family через SSH определяется только вероятностно по SoC/model tokens; PCB revision требует независимого подтверждения. Установленный wheel/package и dry-run не заменяют проверку физической ECC-совместимости, bad-block map, recovery или NAND записи.
