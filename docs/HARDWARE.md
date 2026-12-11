# Аппаратная карта Antminer S9 XC7010

## Идентификация и уверенность

| Параметр | Результат | Статус/источник |
|---|---|---|
| Плата | Antminer S9 ControlBoard XC7010, физическая ревизия сообщена как V1.2 | В проекте схема Rev V1.0; сверить маркировку конкретной платы |
| SoC | Xilinx Zynq-7000 XC7Z010-CLG400 | Идентификатор extracted bitstream и отчёты |
| CPU | 2× ARM Cortex-A9, ARMv7-A, SMP | Linux runtime |
| Частота | Около 666.7 MHz в прежнем Linux tree | Зависит от clock tree/образа |
| DDR | Linux видит 1 GiB (MemTotal 1,026,248 KiB); U-Boot сообщал 512 MiB | Противоречие не закрыто; не экстраполировать диапазон без текущего `bdinfo`/DT |
| NAND | Micron MT29F2G08ABAEAWP, SLC, 256 MiB | Linux/ID и chip datasheet references в NAND reports |
| SD | 16 GB class; историческая карта MBR FAT + ext4 | SD физически отсутствовала в последних no-SD проверках |

## Носители и память

NAND: 2048 blocks × 128 KiB; page 2048 + OOB 64; всего 2048 blocks. Историческая logical MTD partitioning: `mtd0` offset 0, size 32 MiB, physical blocks 0–255; `mtd1` offset 32 MiB, size 233,963,520 bytes, blocks 256–2040. Blocks 2041–2047 excluded from the partitions and preserved because of legacy/Linux BBT and factory/bad-block semantics. Это карта именно исследованной системы, не универсальный профиль для другой ревизии/загрузчика.

DDR резерв SDRDMA в проверенной конфигурации: `0x1f400000–0x1f5fffff`, 2 MiB `no-map`; исторические буферные адреса `0x1f410000` и `0x1f420000`. DMA cache coherency/driver lifecycle caveats — в [SDRDMA_RESEARCH.md](../reports/SDRDMA_RESEARCH.md) и [SDRDMA_PHYSICAL_TEST.md](../reports/SDRDMA_PHYSICAL_TEST.md). Не назначать эту область обычному CMA или загрузочным данным.

## Интерфейсы

| Интерфейс | Подтверждённое | Граница знания |
|---|---|---|
| Ethernet | GEM0/macb `eth0`, PHY address 1, PHY ID `0x03625e62`, проверен 1 Gbit/s full duplex | Указанная скорость — тестовая конфигурация и кабель |
| UART | PS UART, host `/dev/ttyUSB0`, 115200 8N1; эксклюзивный `tools/uartctl.py` | Одновременно только один serial client; recovery tool не подбирает пароль |
| USB | Контроллер доступен согласно конкретному DT/образу | USB recovery/host ports не сертифицированы на всех физических разъёмах |
| JTAG | Zynq-7000 поддерживает JTAG как семейство | Разъём, кабель и реальный recovery этой платы не проверены |
| SD/MMC | SD обнаруживалась и имела FAT/ext4 на ранней системе | Контроллер и геометрия зависят от DT и карты; последняя проверка автономной загрузки была без SD |
| SPI | `spidev0.0` был в исходной Ubuntu | Нет общего подтверждения использования в нынешнем Buildroot; не писать неизвестные устройства |
| I2C | PS controllers существуют в SoC | Плата/pin routing и адреса устройств не подтверждены |
| GPIO | Linux `zynq_gpio`, gpiochip0, 118 lines в проверенной сборке | Нумерация из конкретного gpiochip, не глобальный универсальный номер |
| FPGA | PL bitstream исторически присутствует в BOOT image; FPGA manager показывал `operating` | Этот статус не доказывает совпадение live bitstream с локальным файлом или RX/TX |
| XADC | PS/PL monitoring capability зависит от DT | Это не внешний RF ADC; реальный приёмный тракт отсутствует |

## LEDs и будущие линии управления

| Маркировка | Линия | Проверка |
|---|---|---|
| D15 `3.3PWR` | аппаратный индикатор | Не управлять программно |
| D1 `DONE` | NAND/FPGA DONE status | Не управлять программно |
| D2 | PS MIO15 / GPIO offset 15, active-low | Импульсы и работа LED service подтверждены |
| D3 Red | PS MIO37 / offset 37, active-high | Подтверждено пользователем визуально и Stage 11.3 |
| D3 Green | PS MIO38 / offset 38, active-high | Подтверждены двойные вспышки при WebSDR работе |
| D5–D8 | FPGA PL BANK35 package pins | Не PS GPIO; bitstream не менялся для LED |
| EN1–EN9 | MIO28–MIO36, headers J1–J9 | Зарезервированы для будущей периферии; не переключать без схемы/нагрузки |

Названия внешних разъёмов и электрические характеристики нельзя считать полностью установленными по одному pin map. Перед подключением аттенюаторов, антенных реле или предусилителей нужны проверка схемы нужной ревизии, continuity/level measurement, safe-state и защита драйвера.

## Источники

Конкретные локальные отчёты: [INITIAL_AUDIT](../reports/INITIAL_AUDIT.md), [FPGA compatibility](../reports/FPGA_COMPATIBILITY.md), [LED hardware](../reports/STAGE11_3_LED_HARDWARE.md), [NAND final layout](../reports/NAND_FINAL_LAYOUT.md). Datasheet/schematic attribution and revision caveats are recorded in `research/` and those reports. Профиль [antminer-s9-xc7010-v1.2.json](../profiles/antminer-s9-xc7010-v1.2.json) машинно-читаемый, но не заменяет physical validation. Устаревшая краткая карта DEVICE.md сохранена в истории Git; актуальная навигация находится в [указателе документации](README.md).
