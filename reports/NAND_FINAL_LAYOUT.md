# Предлагаемая NAND/SD компоновка автономной системы

Статус: архитектурная рекомендация для подготовки. **Не является картой для
записи или готовым образом.** Полный SDR/IQ и RF-тест ещё не пройден. Read-only raw capture физически
проверен, но формат и частота отсчётов неизвестны; постоянную систему пока не
разворачивать.

Этап 6 (05.11.2026): текущая RAM Buildroot по SSH подтверждена как NAND-disabled
(`/proc/mtd` пуст, `/sys/class/mtd` пуст, NAND platform device отсутствует).
Полные captures прошли SHA256, но фактическая BBT без безопасного NAND reader
не получена. Подготовлены host `mtd-utils` и provisional UBIFS candidate; это не
меняет оценку NO-GO и не является ECC-aware raw NAND image. Подробный журнал и
точные ограничения — [STAGE6_NAND_PREPARATION.md](STAGE6_NAND_PREPARATION.md).

## Геометрия и известные резервы

Micron MT29F2G08ABAEAWP: 256 MiB, 2048 eraseblocks × 128 KiB, page 2048+64 B.
Фактические raw+OOB резервные dumps по 276,824,064 B SHA256 проверены. Они
содержат BOOT-HYBRID в первых 3,194,200 байтах main area. Правильный on-die ECC
full corrected backup и подтверждённая актуальная BBT-карта ещё не получены.

Исторические кандидаты BBT: legacy около blocks 2044/2041, Linux host BBT в
blocks 2047/2046. Это требует зарезервировать хвост, но формат/статус и рост
bad-blocks надо подтвердить новым reader прежде чем MTD partitioning. ECC
между BootROM, FSBL, U-Boot и Linux сейчас нельзя считать единообразным.

## Целевая логическая схема (предварительно)

| Диапазон/том | Назначение | Примечание |
|---|---|---|
| Первые 4 MiB (ориентир blocks 0–31) | фиксированный BOOT.BIN: FSBL + необходимый PL image + U-Boot | Существующая image длиной 3.19 MB помещается только при достаточном числе good blocks и совместимой BootROM bad-block/ECC процедуре. Точная граница не утверждена. |
| Остаток основной области до хвостового reserve | UBI container | `ubiattach` не выполнять до отдельного разрешённого теста; определить VID/EC geometry, min I/O, subpage, ECC и bad PEB reserve. |
| UBI `kernel_a`, `kernel_b` | подписанный/хэшированный FIT (kernel+DTB) | A/B объёмы, размеры закрепить по реальному candidate FIT; хранить атомарно, проверять hash перед переключением. |
| UBI `rootfs_a`, `rootfs_b` | минимальный базовый rootfs, предпочтительно UBIFS или read-only SquashFS+UBI block | Выбрать после kernel config/обновлений и flash budget; держать без SDR/WebSDR тяжёлых библиотек. |
| UBI `persist` | сетевые настройки, SSH host keys, калибровки, выбранный профиль, boot state | атомарные versioned записи, ограничивать износ; recovery defaults доступны при повреждении. |
| UBI `log` | ограниченные системные журналы | По умолчанию volatile; сохранять только диагностические срезы. |
| хвостовые blocks | BBT, заводские/grown bad blocks, spare | Временный консервативный резерв — 16 eraseblocks (2 MiB) при разметке UBI. Его фактические границы заменить по прочитанным BBT и исходникам конкретной сборки. |

В качестве исследовательского старта можно рассматривать raw BOOT область 0–4
MiB, UBI около 4–254 MiB, последние 2 MiB исключить. Это **не команды и не
финальная геометрия**: UBI не должен пересечь реально зарезервированные BBT,
а BootROM/FSBL могут искать/читать загрузчик по физическим правилам, которые
обычная MTD-разметка не заменяет.

При 250 MiB UBI capacity A/B rootfs и kernel volumes технически помещаются,
но окончательный размер считать после включения UBI/UBIFS/SquashFS в конкретном
ядре и измерения rootfs tar/UBIFS overhead, bad-PEB reserve и минимального
обновляемого образа. Не резервировать большие приложения WebSDR в NAND.

## Загрузочная цепочка и обновление

Цель: BootROM → совместимый FSBL → U-Boot с правильной Micron on-die ECC/BBT
политикой → UBI boot selection → kernel+DT → A/B base rootfs. Сначала загрузка
должна продолжать диагностическую работу без SD; SD — optional app/data bundle.
Пока в BootROM/FSBL/U-Boot остаются неизвестные BBT side effects, даже обычная
перезагрузка не считается гарантированно read-only.

Обновление должно записать только неактивный слот, проверить hash/структурные
CRC, записать новый boot-state как последнюю атомарную операцию, затем загрузить
его и подтвердить health через UART/SSH; при timeout вернуться в прежний слот.
Bootloader environment не размещать по угаданному offset; сначала доказать,
что установленная U-Boot имеет UBI env backend и redundant/atomic update.
Recovery UART работает только если BootROM/FSBL/U-Boot доступны; для потери
FSBL нужен реально испытанный SD-boot strap или JTAG, сейчас это не подтверждено.

## SD

SD остаётся необязательным и не несёт критический для базовой загрузки kernel,
DT, SSH ключи или profile dispatcher. Предложение: один ext4 data/app volume с
разделами apps, bitstream profiles и user-data как директории/manifest; не
монтировать автоматически с `rw` до идентификации UUID и ошибок. IQ записи и
логи имеют ограниченную ёмкость и политику удаления. Отсутствие/повреждение SD
должно привести к diagnostic/base profile, не к boot failure.

## Что нужно для перехода к flash-ready

1. Испытать отдельный исправный SDR path, завершить Stage 5 app/driver ABI.
2. Подготовить/проверить boot monitor и ECC-aware reader без BBT repair, получить
   feature/status map и corrected full image с page/block status.
3. Сверить exact boot image, ECC/OOB, physical skip-bad policy, BBT copies,
   good-block reserve и уже подтверждённый recovery medium.
4. Собрать candidate FSBL/U-Boot/kernel/DT/rootfs/UBI offline и проверить хэши,
   sizes, A/B transitions и power-fail model.
5. Перед первой erase/program представить адресный план и использовать только
   уже разрешённый конкретный способ/объём после выполненных gates; резервные
   captures не изменять.

## Классификация

- **Подтверждено:** NAND geometry/source dumps/backup checksums, точные boot
  bytes по raw+OOB, Stage 2 Buildroot RAM запуск.
- **Предварительная рекомендация:** split fixed boot area + UBI A/B base system
  + persistent small state, SD optional application/data store.
- **Не проверено:** точное physical MTD offset map безопасных boot slots,
  corrected all-NAND backup, NAND ECC uniformity, UBI attach/write recovery,
  A/B bootloader integration, SD-absent physical boot.
