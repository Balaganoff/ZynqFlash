# Этап 2: восстановление и RAM-boot — проверенность процедуры

## 1. Честный статус

**Подтверждено прежним аппаратным экспериментом:** SSH root, UART TX/RX и
root-команды через временную консоль; эти действия не повторялись на этапе2.

**Подтверждено новым локальным экспериментом:** целостность сохранённых BOOT
артефактов, точная модель ECC/BBT и подготовка NAND-disabled DT. Результат сборки,
FIT и проверки userspace указан в BUILDROOT_STAGE2.md.

**Подтверждено кодом:** стандартный boot может записать NAND до получения
U-Boot prompt — FSBL repair BBT, затем U-Boot probe/repair. Поэтому обычный reboot
не разрешается считать безопасным. Одного изменения Linux DT недостаточно для
предотвращения записей ранних стадий.

**Не проверено:** аппаратный вход в U-Boot без NAND writes, фактический environment,
RAM-boot, запуск/откат нового Linux на плате, SD strap/JTAG fallback и физическое
восстановление загрузчика. В условиях прямого запрета reboot/NAND reinit/OS changes
проверить это экспериментально невозможно. Ниже процедура с явными gates,
а не выдуманный успешный протокол восстановления.

В сохранённом kernel config `CONFIG_KEXEC` выключен. Стандартный kexec из
нынешнего Linux не является готовым способом обойти ранний FSBL/U-Boot.

## Stage 6 read-only status snapshot (05.11.2026)

SSH подтвердил работающую `websdr`, Linux5.15.36 Xilinx из initramfs. `/proc/mtd`
содержит только строку заголовка, `/sys/class/mtd` пуст, NAND platform device
не присутствует в запущенном DT. Это позволяет безопасно проверять только RAM
систему, но не получить актуальную BBT. Host USB tree показывает FTDI UART и не
показывает отдельный JTAG adapter; физический JTAG header и SD boot strap всё
ещё не установлены. Ключ SSH был сверен с ранее сохранённым UART fingerprint.
Ни reboot, ни NAND command, ни SD access, ни UBI attach не выполнялись.

## 2. До аппаратного эксперимента

1. Сохранить два физических captures и historical archive; проверить SHA256SUMS.
   Не использовать host-ECC corrupted main4MiB как BOOT source.
2. Выбрать канонический BOOT для конкретной цели: прежний заводской образ и нынешний
   hybrid различаются. Hybrid сейчас совпадает с raw3 194 200 байт; прежний original
   содержит U-Boot2014.01. «Исходный» нельзя понимать неоднозначно.
3. Подтвердить доступность JTAG либо внешней SD-загрузки с нужными straps. UART
   работает только после исправного BootROM/FSBL/U-Boot и сам по себе не восстанавливает
   стёртый FSBL. Доступность JTAG/управление straps пока не установлены. Локальный USB inventory
   показывает FT232 UART, отдельный JTAG-адаптер в нём не обнаружен; это не
   доказательство отсутствия JTAG-разъёма на плате.
4. Подготовить read-only FSBL/monitor или другую цепочку, обходящую запись BBT
   **до U-Boot**. Linux guard patch после загрузки этот вопрос не решает.
5. Получить отдельное разрешение на выбранный boot/reinitialization эксперимент.
   Оно не включает media program/erase. Любая необходимость repair BBT означает
   остановку и новый конкретный план согласования, а не автоматический recovery.

## 3. Получение prompt и environment

После выполнения всех условий раздела 2, включая безопасную раннюю цепочку
и отдельное разрешение на аппаратный эксперимент:

- Открыть UART одним uartctl до reset, сохранять raw+events; не допускать второго
  клиента, оценить ранее замеченный некорректный байт serial.
- В разрешённой read-only chain остановить autoboot, сначала `version`, `bdinfo`,
  `help`, затем `printenv`. Эти команды после безопасного prompt не должны
  инициировать NAND backend; конкретный command path сверить с собранным source.
- Снять bootcmd, boot_targets/modeboot, bootargs, load addresses, env backend и
  offsets из фактической сборки. Не запускать saveenv/env save/env erase.
- `nand info/bad/read`, `mtd list` и чтение NAND environment способны вызвать
  lazy probe; разрешать только после доказанного отключения auto-BBT writes.

Офлайн проверены env-кандидаты в первых32 МиБ raw по границам2К, размерам4/16/64/
128/256 КиБ, с4/5-байтными заголовками CRC. Валидных CRC-кандидатов не найдено;
0x01000000 начинается0xff. Это не доказательство отсутствия environment: raw
ошибки, иные offsets/backend/defaults остаются возможны. Результат в
research/stage2/environment-scan.json. Compiled defaults из BOOT не выдаются
за фактический результат printenv.

## 4. Точная карта bad blocks

Использовать будущий reader из ECC_FINAL.md: физические страницы, on-die ECC,
per-page status, без skipbad и без MarkBlockBad/BBT updates. Считать обе legacy
таблицы по физическим адресам, даже mirror2041 вне стандартного окна. Сравнить
corrected bitmap, raw bitmap, markers и error statuses. Расшифровывать01 как
XNandPs reserved для legacy, а не автоматически как grown-bad.

Показанная raw-карта —3 reserved и2 factory-code entries, но сама она не прошла
чтение правильной ECC. Нельзя прямо писать её поверх Linux BBT или гарантировать
по ней физическое здоровье/восстановимость. История «4 bad» должна быть сверена
с сохранённым адресным журналом U-Boot либо новым разрешённым read-only reader.

## 5. Подготовленный запуск минимальной ОС из RAM

Артефакт RAM FIT объединяет существующий сохранённый kernel5.15, локально
изменённый DT и новую rootfs.cpio.gz. В DT выключены PL353 parent и NAND child;
2-МиБ SDR reserved-memory сохранена. initramfs должен стартовать через `/init`,
который монтирует devtmpfs перед `/sbin/init`. `rdinit=/sbin/init` обходил бы этот
шаг и здесь не используется.

Предпочтительна передача FIT в RAM по TFTP, без копирования на NAND/SD. Для будущей
проверки после gates, при подтверждённых командах/адресах:

```text
version
bdinfo
printenv
setenv autoload no
setenv bootargs 'console=ttyPS0,115200 clk_ignore_unused earlycon root=/dev/ram0 rdinit=/init'
# Настроить только volatile ipaddr/serverip для реальной сети.
# Передача подготовленного, проверенного по SHA FIT в свободную DDR:
tftpboot 0x08000000 websdr-stage2-ram.itb
bootm 0x08000000#conf-ram
```

Это **не выполненный сеанс**. Адрес0x08000000 необходимо сверить с bdinfo,
размером FIT и реально занятой DDR; kernel entry/load0x00200000 взят из текущего
FIT. Нельзя сохранять environment. Команд загрузки FPGA в процедуре нет, но
безопасность состояния PL после выбранной ранней цепочки и прекращение прежнего
DMA должны быть подтверждены до boot; DDR reserve сам по себе не останавливает DMA.

Критерии: UART init без ошибок, RAM root, NAND controller не появился в sysfs,
нет ubiattach и SD mounts, DHCP+SSH доступны, rootfs не зависит от карты. Только
после этого тестировать отсутствие SD. Текущий этап запрещает выполнение этого boot.

## 6. Возврат к существующему SD Linux

Предпочтительно возврат из того же безопасного U-Boot monitor, не reset с
непроверенным NAND probe. Сохранены current image.ub/DT/bitstream и исходные
uEnv.txt/boot.scr. Существующий SD Linux требует bootargs mmcblk0p2 и SDR bitstream;
его стандартный DT снова включает NAND и может исправлять BBT. Поэтому запуск
старого image.ub при текущем запрете BBT writes **тоже нельзя объявить безопасным**.

Нужны два заранее проверенных варианта: read-only rollback DT с тем же старым
kernel/rootfs и процедура возврата оригинальных settings после снятия ограничений.
Пока не разрешено и не испытано ни одно. Не включать `fpga loadb` в текущий этап:
менять работающую FPGA запрещено.

## 7. Восстановление BOOT при будущей разрешённой записи

Теперь это только проект acceptance checklist:

- Исправные source BOOT и правильная ECC, точный размер3 194 200 и padding до
  физически согласованного диапазона; старые3 276 800 байт — исторический факт,
  а не автоматически новый erase range.
- Проверенная карта skipbad и различие physical/logical offsets BootROM/FSBL.
- Явная политика ECC/OOB и BBT для BootROM/FSBL/U-Boot/Linux.
- Проверенный аппаратный fallback, выдерживающий повреждение первого FSBL.
- Доказанное обратное чтение правильной ECC и компонентные checksum/CRC.
- Пользовательское подтверждение конкретной первой erase/program операции.

Команды стирания/программирования здесь намеренно не выдаются как проверенные:
условия corrected backup, BBT и fallback ещё не выполнены. На этапе2 исходные
BOOT.BIN и NAND array не переписывались.
