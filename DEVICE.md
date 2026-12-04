# Краткая карта устройства

Подробная карта и источники: [docs/HARDWARE.md](docs/HARDWARE.md). Загрузка и ECC/BBT: [docs/BOOT_STORAGE.md](docs/BOOT_STORAGE.md). Машиночитаемый профиль: [profiles/antminer-s9-xc7010-v1.2.json](profiles/antminer-s9-xc7010-v1.2.json).

| Свойство | Текущие данные | Доказательная оговорка |
|---|---|---|
| Плата | Antminer S9 control board, XC7010, сообщена V1.2 | Схема в дереве — XC7010 Rev V1.0; проверить silkscreen конкретной платы |
| SoC | XC7Z010-CLG400, dual Cortex-A9 ARMv7-A | Speed grade не определён |
| DDR | Linux runtime 1 GiB, MemTotal 1,026,248 KiB | U-Boot сообщил 512 MiB; конфликт не разрешён |
| NAND | Micron MT29F2G08ABAEAWP, 256 MiB, 2048+64, 128 KiB erase | ECC/OOB несовместимость между путями описана в reports/ECC_FINAL.md |
| NAND map | mtd0 32 MiB blocks 0–255; mtd1 233,963,520 bytes blocks 256–2040; хвост 2041–2047 вне разделов | Подтверждено для установленной конфигурации, не универсально |
| Boot | NAND: BootROM → FSBL/PL → U-Boot 2022.01 → boot.scr → UBI/UBIFS | Автозагрузка без SD отражена в Stage10/11 физических отчётах |
| Ethernet | GEM0/macb, PHY addr 1, 1 Gbit/s test; адрес определяется локальной сетью | DHCP/IP может измениться |
| UART | Host `/dev/ttyUSB0`, 115200 8N1, `tools/uartctl.py` | Один serial client за раз |
| SD | 16 GB, исторически MBR FAT+ext4 | Удалялась для cold boot; не использовать как текущую rootfs |
| SDR DMA | Исторический v11; DDR reserve 0x1f400000–0x1f5fffff в тестированном DT | RF ADC/TX не подтверждены |
| WebSDR | eRadioSDR original UI/backend, HTTP 8073, synthetic test source | Настоящий ADC/RF отсутствует в подтверждённой конфигурации |
| LEDs | D2=MIO15 active-low; D3 red=MIO37 active-high; green=MIO38 active-high | Физически/визуально проверено; EN1–EN9 MIO28–36 не трогать |

Аппаратные выводы помечайте как измеренные, полученные из исходника или неподтвержденные. Не считайте старые сообщения пользователя измерениями, если последующие отчёты их не сверили.
