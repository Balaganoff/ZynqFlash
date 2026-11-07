# Восстановление: готовность и последовательность

## Что проверено

- SSH по ключу, полный root-доступ к работающему Linux.
- UART115200 8N1: RX marker, TX login prompt, выполнение hostname/uname/id
  через временную root-shell. Serial-getty восстановлен, active.
- Сохранены текущий BOOT/FIT/bitstream, прежние NAND-образы, полный main+OOB.
- BOOT_MODE0x4; текущий raw BOOT совпадает с BOOT-HYBRID.BIN.

## Что ещё не доказано

U-Boot prompt/autoboot interruption после reboot, реальное environment,
доступные команды FAT/TFTP/CRC, работоспособность SD boot при смене straps,
наличие/доступ JTAG. UART не является самостоятельным способом восстановления
стёртого FSBL. До этих проверок запись первичной загрузочной области запрещена.
Полные raw+OOB имеют небольшие расхождения; нужен corrected backup с правильной ECC.

## Вход в U-Boot

Пока не выполнялся: его NAND probe может создавать BBT, см. NAND_ECC.md.
Следующий эксперимент должен либо использовать доказанно не пишущий BBT probe,
либо отдельно согласовать конкретное изменение метаданных NAND. Нельзя считать
обычный reset гарантированно беззаписным действием.

После снятия этого ограничения:

1. Убедиться, что UART свободен (`fuser /dev/ttyUSB0`); один uartctl с raw log.
2. Проверить SSH, наличие неповреждённых SD recovery-файлов и их хэшей.
3. Начать захват UART до штатного reboot; прервать autoboot только в его окне.
4. Первые команды чтения: `version`, `bdinfo`, `printenv`, `help nand`, `help fatload`.
   `nand info/bad` могут впервые инициировать NAND probe: заранее проверить код.
5. Записать environment в host log. Не применять saveenv, env default -a,
   nand scrub/erase/write/markbad или filesystem repair.

## Возврат к существующему SD Linux

Ниже проект процедуры, **не проверенный сеанс U-Boot**. Требуются mmc0:1,
fatload, fpga loadb и bootm именно текущей сборки; адреса взяты из её uEnv.txt.

```text
mmc dev 0
mmc rescan
fatload mmc 0:1 0x02000000 design_1_wrapper.bit
fpga loadb 0 0x02000000 ${filesize}
fatload mmc 0:1 0x01000000 image.ub
bootm 0x01000000
```

Команды читают SD и меняют RAM/PL; они не программируют NAND. Не запускать
старые DMA users до reconfiguration. После boot проверить UART/SSH, kernel
cmdline, SD-root, FPGA state, SDRDMA и WebSDR. Наличие этих команд в скрипте
не заменяет фактическую проверку. Учесть автоматические записи BBT Linux.

## Требования к будущему flash-плану

До первой erase/program операции должны быть конкретно заполнены:

- Два вида backup: физический main+OOB и corrected logical с доказанным ECC;
  SHA256, CRC компонентов и точная карта bad blocks.
- Диапазоны erase, источники payload, длина файла и padding, размер записи
  в физических/логических блоках, алгоритм skipbad и ECC/OOB.
- Совместимость BootROM, FSBL, U-Boot и Linux, политика всех BBT.
- Способ возврата при отказе самого первого загрузчика, реально проверенный
  SD boot либо JTAG; при сохранном U-Boot — загрузка проверенного rescue в RAM.
- Проверка результата: обратное чтение правильным ECC, hash/CRC, загрузка,
  критерии отката. Старые backups не стираются и не перезаписываются.
- Пользовательское подтверждение именно этого диапазона и способа записи.

В этой сессии flash-план не выдаётся как готовый: не выполнены условия ECC,
карты bad blocks и восстановления первичного FSBL. Продолжать можно офлайн
и с подготовкой read-only diagnostic образов.
