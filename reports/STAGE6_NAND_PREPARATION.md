# Stage 6 — подготовка первой установки Buildroot в NAND

Дата: 05.11.2026. Плата не перезагружалась; NAND/SD/FPGA не изменялись.
Работа разделена на офлайн-артефакты и проверки, которые нельзя безопасно
выполнить на текущем runtime.

## Результат и стоп-условие

Первую запись NAND пока выполнять нельзя. На текущей Buildroot NAND-контроллер
исключён из DT: по SSH `/proc/mtd` содержит только заголовок, `/sys/class/mtd`
пуст, platform NAND device отсутствует. Дамп текущей BBT из работающего runtime
невозможен. Включение контроллера, загрузка стандартной NAND-системы, U-Boot
`nand*`, Linux MTD probe и UBI attach могут создать/исправить BBT; проверенные
исходники подтверждают этот путь. Поэтому контроллер не включался.

В host USB inventory виден FTDI UART, но отдельный JTAG адаптер не обнаружен.
Наличие разъёма JTAG/SD-boot strap, положение strap и реальная возможность
независимо восстановить FSBL физически не установлены. Файл SD `BOOT.BIN`
сохранён локально, но его безопасный boot/recovery path не испытан.

## Доказательства и карта BBT

Полные raw+OOB backups проверены по `backups/2026-11-04/SHA256SUMS`; обе NAND
копии по 276,824,064 байта сохранены без изменений. Их различия и BBT анализ
описаны в `ECC_FINAL.md`, `BBT_FINAL.md` и `NAND_DIFFS_STAGE2.md`.

Из старых дампов офлайн извлечены следующие BBT-копии (это **не актуальная
аппаратная карта**):

| Тип / копия | Блок | Main offset | Кодировка |
|---|---:|---:|---|
| Legacy mirror `1tbB` | 2041 | `0x0ff20000` | XNandPs: 2043–2045 reserved, 2046–2047 factory-code |
| Legacy primary `Bbt0` | 2044 | `0x0ff80000` | та же bitmap |
| Linux mirror `1tbB` | 2046 | `0x0ffc0000` | все 2048 entries выглядят good |
| Linux primary `Bbt0` | 2047 | `0x0ffe0000` | все 2048 entries выглядят good |

Legacy и Linux tables конфликтуют. BBM scan старых captures не обнаружил
нулевых маркеров в просмотренных первых OOB-байтах страниц; это не опровергает
записанную историю блоков. Нельзя выводить из этого, что физически bad ровно
0, 2, 4 или 5 блоков. Сообщение «четыре bad blocks» не сопровождено адресным
журналом. До отдельного corrected reader фактическая карта остаётся неизвестной.

## ECC и чтение/восстановление

| Стадия | Источник / ожидаемый путь | Статус для конкретной платы |
|---|---|---|
| BootROM | UG585 описывает on-die ECC для поддерживаемых NAND; иначе controller ECC | документировано, но runtime path не измерялся |
| FSBL | исходник XNandPs 2022.2 для Micron ID `2c:da`: feature `0x90=08`, проверка readback, on-die + controller bypass, fallback 1-bit | бинарник на плате имеет дату 2018; совпадение с просмотренным исходником не доказано |
| U-Boot | просмотренный Xilinx source включает on-die по ID/readback и меняет OOB layout; BBT scan/repair в probe | exact build/options текущего U-Boot не установлены; auto-BBT side effect подтверждён source |
| Linux | сохранённое чтение было PL353 host 1-bit ECC, OOB `52–63`; модель точно воспроизвела прежние 491 correction и 5204 failures | не совместимо как способ декодировать все существующие on-die страницы; feature/status при том чтении не записаны |

Итак, совместимость всех четырёх стадий **не подтверждена**. Datasheet
Micron MT29F2G08ABAEAWP задаёт on-die 4-bit correction/5-bit detection и ECC
в областях OOB 8–15, 24–31, 40–47, 56–63; controller host ECC использует OOB
52–63. Нельзя применять одну схему ко всему NAND. Также host `nanddump --noecc`
не доказывает, что ECC внутри NAND была отключена.

Проверенная спецификация безопасного reader имеется в `ECC_FINAL.md`, но
аппаратной реализации, которая отключает scan/repair, читает feature/status на
каждой странице и делает полный corrected dump, пока нет. Правильный backup
должен содержать неизменённые main+OOB capture, corrected main и sidecar по
физической странице: ECC mode, Micron status/FAIL, BBM, обе legacy/Linux BBT,
хэши block/page и CRC. Неисправимая страница остаётся помеченной error, а не
восстанавливается мозаикой двух чтений.

## Независимое восстановление

- SD BOOT требует установленного BOOT_MODE strap и испытанного образа. Ни
  положение strap, ни прохождение FSBL/U-Boot с обходом NAND BBT не подтверждены.
- Текущий носитель содержит `BOOT.BIN` 3,194,200 байт (SHA256
  `c7f85167c4e739b59e8b785609f502039469157a6ebebfbc9eb8ace65d2fe9a6`),
  bitstream 2,083,852 байт и `image.ub` 4,610,392 байт. Это сохранённые старые
  кандидаты, не проверенный независимый recovery kit.
- JTAG: FTDI UART присутствует, отдельный JTAG adapter не обнаружен. JTAG header,
  PS initialization, XSCT/hw_server/Bootgen toolchain и фактический JTAG load не
  проверены. XSA/HDF не найден; поэтому точный FSBL и корректный BOOT.BIN
  заново собрать сейчас нельзя.
- UART работает только если BootROM/FSBL/U-Boot доступны; он не восстанавливает
  стёртый FSBL сам по себе.

## Офлайн Buildroot-кандидаты

Уже существующий Stage 2 RAM FIT физически загружался ранее и остаётся RAM-only:

| Артефакт | Размер | Роль / ограничение |
|---|---:|---|
| `build/stage2/ram-boot/websdr-stage2-ram.itb` | 7,904,868 B | проверенный RAM FIT, NAND отключён в DT; SHA256 `0e0942b074bd6f3bad33a82f476b92aecc2e7d17b22b5e99fede84a7cda18da3` |
| `kernel.bin` | 4,594,248 B | Linux 5.15.36 Xilinx kernel, ранее физически проверен; SHA256 `96fa673fad3c97cc71d55e30cd9d96e13cb8f0b94b577ce50239250979a6e6df` |
| `websdr-ram.dtb` | 14,951 B | безопасный тестовый DT, NAND отсутствует; SHA256 `dc6d90face1eccf8bd4568e6d672a222336e01aaf73fe8af5f8c52a95119cc14` |
| `rootfs.cpio.gz` | 3,294,291 B | базовая initramfs, ранее физически/QEMU проверена; SHA256 `bd0789c877a8d805bd15d547ca8c180fc657ab18a2c66bf635bd484b7d0a8064` |

Офлайн собран host `mtd-utils 2.3.1`, включая `mkfs.ubifs`, `ubinize`, `fsck.ubifs`;
версии проверенных исполняемых файлов сохранены в
`logs/stage6-mtd-tools-version.txt`.
Также создан кандидат `images/stage6/buildroot-minimal.provisional.ubifs` из
Buildroot rootfs дерева 8.4 MiB с параметрами:

```
min I/O=2048, LEB=126976, max LEB count=1984, compression=zlib
size=5,713,920 bytes
SHA256=897e676c5621963cc478ea59ceaf7841fb287fded91bce5e47e4291efee27e
```

Параметры `-m/-e/-c` — provisional UBI image geometry, не ECC declaration и не
разрешение для записи. Все 3,085 распознанных UBIFS nodes, включая один
superblock, прошли локальную CRC-проверку `tools/check_ubifs_image.py`; список
проверок: `images/stage6/buildroot-minimal.provisional.ubifs.audit.json` и
`logs/stage6-ubifs-audit.json`. Один полный локальный offline suite завершился
8/8 tests passed (OOB/BBT parsing, standalone BBT replay, PL35x syndrome model,
UBIFS CRC, UBI header/volume CRC и другие фикстуры). Повторный полный suite при
параллельной kernel compile дал 7/8: UART PTY-тест не дождался event-файла за
2 секунды; отдельный повтор `test_tools.py` прошёл 3/3. Сохранён flaky log
`logs/stage6-unit-tests-cpu-contention.log`; повтор полного suite после kernel
build ещё нужен. Это проверки инструментов/моделей, не аппаратного ECC. Этот scan подтверждает внутренние CRC-кандидаты,
но не заменяет UBI/UBIFS mount test на kernel с соответствующей UBI geometry.

Stage 2/5 kernel config не имел `CONFIG_MTD_UBI`/`CONFIG_UBIFS_FS`. Для Stage 6
создан изолированный `build/stage6/kernel/.config` с включёнными UBI/UBIFS.
Сборка `ARCH=arm CROSS_COMPILE=... zImage` завершилась с кодом 0; кандидат
`images/stage6/zImage-ubi-ram-test` — ARM zImage, 4,594,248 bytes,
SHA256 `291c87f4e5cc2e8c396ef4115da70e8bf94023ad3e904f8e86ec883d28e9c45f`.
Сборка использовала Linux Xilinx 2022.2 с текущим Buildroot toolchain; GCC/linker
выдали предупреждения старого исходного кода (включая executable-stack/RWX),
но fatal errors не было. Известный безопасный DT оставлен NAND-disabled;
NAND-enabled DT не создавался/не запускался, потому что он автоматически
инициировал бы небезопасный BBT scan. Следовательно, kernel+DT пока не являются
загрузочной парой для UBIFS rootfs на NAND. В candidate kernel config пока
сохранён Kconfig default `CONFIG_MTD_UBI_BEB_LIMIT=20`; это не измеренная
потребность этой NAND и требует пересчёта после реальной bad-block-карты.
Запущен `tools/test_stage6_kernel_qemu.py` на новом ядре с NAND-disabled DT и
initramfs. Виртуальный Linux дошёл до initramfs, получил DHCP lease `10.0.2.15`,
запустил mdev и Dropbear, показал login prompt. Однако host-forward SSH зависает
до SSH banner, поэтому проверка UBIFS через guest SSH не завершилась. Тот же
SSH/banner timeout воспроизведён контрольным Stage 2 QEMU тестом на прежнем
известном RAM образе; следовательно, эта неисправность не локализует регрессию
нового ядра и не является доказательством его физической загрузки.
Результаты: `logs/stage6-qemu-console.txt`, `logs/stage6-qemu-stderr.txt`,
`logs/stage6-qemu-result.json`; контрольный прогон — `logs/stage2/` и
`research/stage2/qemu-system-result.json`. QEMU завершён и сейчас не работает.
Полный локальный suite после сборки завершился успешно: 8/8 tests passed;
лог `logs/stage6-unit-tests.log`. Проверки касаются парсеров, CRC и моделей,
а не NAND на плате.

**Не собрано:** новый FSBL, новый U-Boot, новый `BOOT.BIN`, NAND-enabled safe DT,
полный UBI/UBIFS rootfs volume, flash update slots. Для FSBL нет XSA/HDF, для
U-Boot нет точной board configuration и доказанного ECC/BBT patch. Не следует
переименовывать существующий RAM FIT или legacy BOOT в NAND-ready image.

## Предварительная карта ёмкости (не физическая разметка)

Физика: 2048 eraseblocks × 128 KiB, page 2048+64, всего main 256 MiB. Старые
BBT-копии находятся в хвосте блоков 2041, 2044, 2046, 2047. Для проектирования
можно оставить номинальный boot window blocks 0–31 (4 MiB) и исключить tail
2032–2047 (2 MiB), оставив nominal blocks 32–2031 для UBI. Сохранённый BOOT.BIN
3,194,200 байт занимает номинально 25 eraseblocks при линейном размещении;
историческая запись 3,276,800 байт равна ровно 25 eraseblocks. В окне 0–31
арифметически остаётся 7 блоков запас, но реальное BootROM/FSBL skip-bad
размещение и границы записи не установлены. Это лишь capacity
budget: unknown bad blocks, BootROM bad-block skipping, точный physical BOOT
layout и конфликт bitmap не позволяют назначить blocks к записи. Статическая
таблица разделов и erase ranges пока не утверждены.

## Обновление и первая запись

Проверенный офлайн сценарий обновления NAND отсутствует. Безопасная модель,
которую надо ещё реализовать/проверить: восстановимый external boot; полный
corrected backup; подтверждённая карта блоков; BOOT slot с spare blocks; UBI A/B
kernel/rootfs; запись неактивного UBI volume через проверенный драйвер; readback
и ECC/status+hash verification; atomic boot-state last. UBI attach/format,
`nandwrite`, erase, `ubiformat`, `saveenv`, а также команды U-Boot/Linux, которые
инициируют probe/BBT, не являются разрешённым шагом до закрытия gates.

Точный command list, физические адреса и ECC/OOB байты нельзя корректно
зафиксировать сейчас: это потребовало бы выдать неподтверждённый физический
mapping и ECC. Первый erase/program range должен быть составлен только после
всех блокеров ниже; текущие резервные копии нельзя изменять.

## Что уже безопасно / что заблокировано

**Безопасно и выполнено:** офлайн SHA256 резервных копий; анализ исходников;
чтение файлов на локальном хосте; SSH чтение `/proc/mtd`/sysfs с текущей
NAND-disabled системой; Buildroot/host-tool офлайн сборка; подготовка UBIFS
кандидата и локальный CRC scan.

**Не выполнять пока:** reboot/reset для обычной NAND boot цепочки; NAND MTD probe;
`nand info/bad/read`, `nanddump` с текущим host ECC; `ubiattach`; любое erase/write,
BBT update/markbad, `saveenv`; загрузку старого SD image до проверки его ранних
NAND side effects; запись SD, пока она нужна как потенциальный recovery medium.

## Блокеры перед первой записью

1. Подтвердить независимый способ восстановления FSBL: SD strap + safe image
   или физически доступный JTAG с собранным/проверенным loader.
2. Получить точную платную XSA/HDF, board clock/DDR/GEM/UART settings и соответствующие
   FSBL/U-Boot исходники/patches; собрать и испытать цепочку без NAND writes.
3. Реализовать и проверить ECC-aware read-only NAND monitor (Micron feature/status,
   page-level status, no BBT creation/update), получить полный corrected dump.
4. Снять адресный bad-block map и согласовать конфликтующие BBT по корректному
   ECC и BBM; установить BootROM/FSBL физическое skip-bad поведение.
5. Собрать NAND-enabled kernel+DT с UBIFS и безопасной BBT политикой, протестировать
   initramfs boot и recovery; измерить volume size/LEB geometry.
6. Только после этого зафиксировать точные PEB ranges, backup/restore script,
   image hashes и первая erase/program команда.

Пока блокеры 1–5 не закрыты, статус первой записи — **NO-GO**.

## Обновление проверки (2026-11-05)

- Повторно проверены SHA256 всех четырёх файлов из `backups/2026-11-04/SHA256SUMS`;
  все совпали. Первоначальный запуск проверки из корня проекта не нашёл файлы,
  потому что manifest содержит относительные пути; успешная проверка выполнена
  из каталога backup. Сами исходные дампы не изменялись.
- Полный offline unit suite: 8/8 passed (`logs/stage6-unit-tests.log`).
- UBI-capable kernel собран локально, но отдельной проверки его SSH/UBIFS
  гостевого доступа в QEMU нет: host-forward banner timeout повторяется и на
  Stage 2 контрольном образе. Физически новое ядро не загружалось.
- Provisional UBIFS candidate остаётся только проверенным по внутренним CRC
  узлам; реальный mount/readback на плате не выполнен. Его размер 5,713,920 B,
  SHA256 `897e676c5621963cc478ea59ceaf7841fb287fdedbd91bce5e47e4291efee27e`.
- `images/stage6/SHA256SUMS` содержит хеши подготовленных RAM-only образов и
  provisional UBIFS. Имена `*-ram-test`/`*-ram-only` намеренно обозначают, что
  это не утверждённые NAND-ready образы.
- Плата, UART, NAND и SD не трогались: не было SSH подключения к плате,
  перезагрузки, повторной инициализации NAND, UBI attach, FPGA изменения,
  стирания или записи.

Итог остаётся **NO-GO для NAND erase/program**. Первая запись не готова ни по
ECC/BBT, ни по независимой recovery boot цепочке, ни по актуальной карте bad
blocks. Offline сборка ядра и UBIFS не снимает эти блокеры.
