# Этап 3: безопасный физический RAM boot — анализ и план

> **Статус обновлён на этапе 4 (2026-11-04):** исторические выводы и запреты
> ниже описывают состояние до физического запуска. RAM FIT впоследствии успешно
> загружен через U-Boot/TFTP на плату; Buildroot работает из initramfs, результаты
> hardware smoke check приведены в [PHYSICAL_RAM_TEST.md](PHYSICAL_RAM_TEST.md).
> В частности, фактическая Linux-система видит **1 GiB RAM** (`MemTotal
> 1026252 kB`), а не 512 MiB. Старый `bdinfo` показывал только bank 512 MiB;
> причина расхождения не установлена. Никакой NAND/SD write не выполнялся.

## Вывод

RAM FIT и rootfs готовы. Подтверждённый локальный путь: сохранённый kernel
5.15.36 + DT с выключенным PL353/NAND + Buildroot cpio.gz, загруженные прямо
в QEMU RAM. В QEMU проверены DHCP и root SSH. UART использован для временной
root-консоли Linux; перезагрузки и записи на плате не было.

Самый безопасный кандидат для будущего физического испытания — **JTAG boot mode
с FSBL/U-Boot диагностической цепочкой, которая вообще не инициализирует NAND**.
Это ещё не проверено: JTAG connector/адаптер не идентифицированы, JTAG reset
и выполнение monitor не проверялись, точный путь FSBL при JTAG не подтверждён
для бинарника этой платы. Нынешний Linux не включает `CONFIG_KEXEC`; из него
напрямую заменить kernel нельзя.

## Что подтверждено

- Проверен SSH и UART. UART Enter показал `WebSdr login:`; проектный transient
  `systemd-run` способ открыл root shell на `ttyPS0`. Выполнены только `id`,
  `/proc/cmdline`, `/proc/mtd`; результат `uid=0`, `root=/dev/mmcblk0p2`, MTD0
  размером 16 MiB. Transient shell завершён, `serial-getty@ttyPS0` восстановлен
  в active и снова выдаёт login prompt. Это подтверждает управление UART при
  работающей ОС, но не autoboot interrupt/U-Boot prompt.
- Live cmdline подтверждает корень на SD. Boot mode `0x4` — более раннее
  измерение; в этой сессии reset не делался и strap register заново не читался.

## Фактический UART/U-Boot сеанс

Пользователь отдельно разрешил один reboot с допущением автоматического BBT
обновления. Он выполнен; serial capture: `logs/stage3-uart-boot.bin` и
`.events.jsonl`. FSBL передал управление U-Boot 2022.01, autoboot прерван одним
Ctrl-C. Логи показывают `FPGA Done !`; FSBL-конфигурация PL произошла при этой
загрузке. Нельзя утверждать, совпала ли эта конфигурация с прежним live PL.
BBT update не запускался командой вручную; автоматическую запись FSBL во время
этой загрузки подтвердить/опровергнуть по UART нельзя.

Фактический U-Boot `bdinfo`: DDR bank `[0x00000000, 0x20000000)`, то есть **512
MiB** в этой boot image, relocaddr `0x1f305000`, U-Boot reserved до `0x1f3fffff`,
SDR reserve `0x1f400000–0x1f5fffff`. Это уточняет прежнее Linux DT/physical
memory report в 1 GiB: доступен только верхний адрес из image runtime, карта
загрузки должна исходить из U-Boot 512 MiB. LMB обозначил `0x08000000` свободным
на момент `bdinfo`; размер FIT 7.9 MB там помещается без пересечения с указанными
reserved ranges. `0x00200000` остаётся kernel load/entry из FIT.

Подтверждено в консоли: U-Boot 2022.01, GEM `e000b000`, PHY address 1, interface
RGMII-ID; `ping 192.168.1.51` successful с volatile `ipaddr=192.168.1.59`,
`serverip=192.168.1.51`, `/24`. Это проверяет линк и U-Boot PHY путь.

U-Boot загрузил environment из NAND и сообщил `bad CRC, using default
environment`; defaults содержат `boot_targets=nand jtag mmc0 mmc1 qspi nand ...`,
`bootdelay=2`, `kernel_addr_r=0x02000000`, `fdt_addr_r=0x01f00000`,
`ramdisk_addr_r=0x03100000`, `loadaddr=0`. Environment не сохранялся. Стандартный
autoboot потенциально снова инициирует NAND scan, поэтому после Ctrl-C его не
запускал.

Проверена попытка передачи FIT в RAM по TFTP: один локальный read-only server
слушал UDP1069, U-Boot volatile `tftpdstp=1069`; сервер не получил RRQ и истёк.
Существующая U-Boot сборка, вероятно, использует UDP69 (переменная destination
port в ней не задействована). На хосте UDP69 требует root privilege; пароль sudo
не запрашивался и сервер на порту69 не запускался. Файл в RAM не принят,
`iminfo`/`bootm` не запускались. Ошибка не меняла NAND/SD, а volatile адреса
сбрасываются при reset.

Текущая плата оставлена на `Zynq>` prompt; второй reset не выполнялся. Сохранённый
log этих команд: `logs/stage3-uart-bdinfo.bin`, `uart-version.bin`, `uart-env.bin`,
`uart-ping.bin`, `uart-tftp-help.bin`, `uart-tftp-load.bin`.

- Zynq-7010, DDR описана как 1 GiB; исторический Linux сообщил MemTotal
  1 026 256 KiB. Это подтверждает доступный объём в той загрузке, но не даёт
  карту свободной DDR для текущего момента.
- SDR DMA резервирует `0x1f400000–0x1f5fffff` (2 MiB, `no-map`). Исторический
  драйвер обращался также к `0x1f410000` и `0x1f420000`. Не занимать эту область.
- FIT payloads: kernel 4 594 248 B, DT 14 951 B, gzip initramfs 3 294 291 B;
  FIT 7 904 868 B. Kernel имеет сохранённый load/entry `0x00200000`.
- RAM DT задаёт `/dev/ram0`, `rdinit=/init`, UART `ttyPS0`, сохраняет SDR reserve
  и выключает NAND-контроллер. FIT hashes проверены локально.
- Реальная плата ранее работала с GEM0 `e000b000`, RGMII-ID, PHY addr1,
  PHY ID `0x03625e62`, link 1Gbps. Тест QEMU этого PHY не подтверждает.
- Boot mode register ранее был `0x4`, определён как NAND. Образ SD содержит
  FSBL 114 708 B, bitstream 2 083 744 B, U-Boot partition с load `0x04000000`
  и DTB partition с load `0x00100000`. Это свойства артефакта, не карта DDR
  после запуска.
- Сохранённый U-Boot script знает ветку boot target `jtag`, выполняющую
  `bootm 0x00200000 0x04000000 0x00100000`; это старый трёхаргументный kernel,
  ramdisk, FDT формат. Это не текущий FIT и не доказательство физически
  работоспособного JTAG chain.

## Варианты загрузки

**JTAG.** UG585 описывает slave boot: внешний host загружает данные через DAP,
CPU ждёт команды. JTAG boot — non-secure; в cascade доступ к DAP идёт через
PL JTAG. На плате нет подтверждённого inventory адаптера/разъёма или проверки
JTAG IDCODE. Xilinx `dow fsbl.elf; con` — типовой способ передать control FSBL,
но FSBL должен сначала корректно настроить PS/DDR. Чтобы обойти BBT, нужен
FSBL, у которого JTAG ветка не вызывает `InitNand`/`XNandPs_CfgInitialize`.
Пока точный FSBL main/JTAG path 2018 binary и HW handoff недоступны, этот обход
обоснован архитектурой, но не доказан для платы.

**SD Boot.** UG585 strap-код SD отличен от NAND; MIO40–47 должны быть разведены
к SD. BOOT_MODE sampled при PS_POR_B. Файл SD BOOT.BIN существует, однако
переключение аппаратных strap сейчас запрещено. Обычная SD цепочка тоже не
автоматически безопасна: скопированный FSBL может сканировать/чинить BBT до
U-Boot. Обычный SD boot не является NAND-bypass, пока FSBL path не проверен.

**NAND Boot.** Текущий strap `0x4` выбирает NAND. Из исходников XNandPs известно,
что `CfgInitialize` запускает `ScanBbt`; U-Boot NAND scan тоже может обновлять
BBT. Обычная перезагрузка для этой цели неприемлема.

**FSBL/U-Boot из RAM.** После JTAG/валидного FSBL загрузить U-Boot в DDR и
использовать volatile `tftpboot`/`bootm` возможно технически. Однако запуск
U-Boot без FSBL требует собственного PS init: DDR PHY, clocks, MIO, UART и
GEM. Просто передать ELF в DDR недостаточно. FSBL обычно размещается/исполняется
из OCM; DDR настраивает FSBL. ROM JTAG сам по себе DDR не инициализирует.

**BOOT_MODE аппаратно.** Режим выбирают MIO strap pins, sampled при POR;
software register read-only. Изменение требует физически подтверждённой схемы
платы, определения резисторов/переключателя, управления питанием/reset и
согласования. Нельзя считать, что на плате имеются пользовательские перемычки.

## DDR адреса и DMA

`0x08000000` из прежнего чернового U-Boot/TFTP плана расположен ниже SDR reserve
и достаточно далеко от kernel `0x00200000`; это лишь кандидат. Он не был
сверен с `bdinfo`, верхом реальной DDR, U-Boot relocation/FDT/stack, FSBL
occupancy, активными FPGA DMA masters или буферами. U-Boot может автоматически
перемещать FIT images в FIT load addresses, поэтому передача файла по адресу
не является доказательством сохранения этого участка. Не запускать `bootm`,
пока все диапазоны не проверены на пересечение с фактическими зонами загрузки.

FPGA сейчас исторически `operating`; SDRDMA v11 использует фиксированную DDR
область и три IRQ, но счётчики IRQ были нулевые. Состояние DMA в момент будущей
загрузки неизвестно. Перезагрузка PS не равна гарантированному reset PL/всех
masters. Нужен либо доказанный безопасный reset/изоляция FPGA, либо monitor,
который обеспечивает тишину masters, не перепрограммируя PL. Текущий запрет
на изменение FPGA остаётся в силе.

## Предварительная процедура после аппаратных gates

Это план, не команды для выполнения сейчас. До него нужны физическая схема
JTAG, распиновка UART, host USB-JTAG адаптер, точный FSBL source/build config,
read-only JTAG FSBL, проверенный U-Boot, карта DDR из фактического `bdinfo`,
выделенный TFTP host/NIC и проверенный link. Сначала установить UART capture;
удерживать reset, подключить JTAG, выбрать BootROM JTAG mode физическими
straps лишь после отдельного согласования; загрузить diagnostic FSBL и затем
U-Boot. Убедиться по UART в версии, `bdinfo`, MAC/PHY и отсутствии NAND scan.
Если U-Boot содержит NAND device/BBT banner — остановиться, не выполнять
`nand`, `mtd`, `saveenv` или команды с неопределённым побочным эффектом.

Только после выбора свободных DDR диапазонов передать FIT по Ethernet/TFTP.
U-Boot IP и server IP задать volatile командами `setenv`, не `saveenv`;
принять файл во временный подтверждённый диапазон. Сверить `filesize` и
SHA256 с локальным `build/stage2/ram-boot/SHA256SUMS`. Уточнить поддерживаемый
FIT конфигурационный syntax командой `help bootm` и source данной сборки.
После отдельного разрешения запустить соответствующий `bootm <addr>#conf-ram`.
Ожидать UART Linux, проверить rootfs `/`, отсутствие mtd0/SD mount, получить
DHCP lease и SSH root public-key login. При отсутствии UART/сети прекратить
передачу, вернуть CPU в monitor/reset только согласованным способом; NAND/SD
при этом не должны участвовать в fallback.

Нельзя обещать «возврат к исходной системе» без reset: RAM Linux заменит
работающую ОС. Возврат потребует reset или power cycle и запуска исходной
загрузочной цепочки; это снова может выполнить FSBL/U-Boot BBT repair.
До отдельного разрешения и доказательства безопасного read-only FSBL возврат
не безопасен. Планировать его как отдельный разрешаемый этап, включая сохранение
текущего состояния FPGA и проверку существующей SD boot цепочки.

## Необходимые локальные сборки

1. Получить точный WebSDR PS7 handoff/XSA и оригинальный FSBL/U-Boot source/config.
   Собрать диагностический FSBL для JTAG: UART init, DDR init, GEM/TFTP-подготовка;
   полностью исключить вызов NAND init/BBT, а не только обработку ошибок.
2. Собрать U-Boot с нужными GEM/PHY драйвером, TFTP, FIT SHA256 проверкой,
   UART console. Удалить NAND-команды или оставить, только если device не
   регистрируется; доказать probe flow по коду. Отключить environment writes
   либо пересылать env только в RAM.
3. Проверить ELF/image address ranges относительно OCM, DDR и reserved-memory;
   прогнать static source audit и QEMU, понимая, что QEMU не моделирует плату,
   ее PHY и SDR DMA ABI.
4. Принести точную схему кабелей и volatile команду на отдельное обсуждение
   до физического reset/JTAG подключения.

## Действия, требующие физического вмешательства или отдельного разрешения

- Осмотр PCB, идентификация JTAG/header/reset/BOOT_MODE резисторов; подключение
  JTAG адаптера и проверка цепи.
- Любой POR, reset, изменение strap/перемычек, SD/NAND boot selection, UART
  autoboot interruption и boot monitor запуск.
- Любая загрузка/запуск нового FSBL/U-Boot/FIT на плате, TFTP с реальным host,
  перенос CPU из текущей ОС, остановка текущего WebSDR/драйверов.
- Любая команда с риском NAND init/BBT repair, запись переменных окружения,
  SD/NAND write, UBI attach, FPGA programming/reset или конфигурационное изменение.

Для Zynq strap/JTAG semantics см. [UG585 Boot Mode Pin Settings](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Boot-Mode-Pin-Settings),
[JTAG Slave Mode Boot](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/JTAG-Slave-Mode-Boot),
[JTAG Boot Sequence](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Example-JTAG-Boot-Sequence)
и [Zynq address-map guide](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Changing-Address-Mapping).
