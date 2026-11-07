# Этап 2: BBT — физические адреса и алгоритмы

Все выводы основаны на сохранённых дампах и закреплённом source2022.2.
Плата не перезапускалась, NAND не переинициализировалась. Классификации:
**эксперимент** — офлайн-измерение; **код** — поведение просмотренного source;
**гипотеза** — происхождение конкретных метаданных; **не проверено** — runtime платы.

## 1. Наблюдаемые таблицы — подтверждено офлайн

| Таблица | Блок | Main offset | Page | OOB signature offset | Version offset/value |
|---|---:|---|---:|---:|---|
| Legacy mirror `1tbB` |2041|0x0ff20000|130624|4|20 /1|
| Legacy primary `Bbt0` |2044|0x0ff80000|130816|4|20 /1|
| Linux mirror `1tbB` |2046|0x0ffc0000|130944|8|12 /1|
| Linux primary `Bbt0` |2047|0x0ffe0000|131008|8|12 /1|

Все четыре512-байтные BBT payload и полные64-байтные OOB соответствующих страниц
идентичны между двумя полными captures. Старые primary/mirror между собой имеют
одинаковый bitmap; новые Linux primary/mirror тоже совпадают, но legacy bitmap
от Linux отличается. Точная карта/hashes: research/stage2/bbt-final-map.json.

Нулевых фабричных маркеров в первых двух OOB-байтах первых двух страниц блоков
сканер не нашёл. Это не опровергает сохранённую BBT: исходные markers могли быть
ранее утрачены, либо таблица отражает другую историю. Это гипотезы.

## 2. Семантика двухбитных значений

**Подтверждено кодом:** XNandPs standalone хранит на flash:

| Raw code | XNandPs flash meaning | Linux/U-Boot generic при reserved_block_code=0 |
|---|---|---|
|00|factory bad|factory bad|
|01|reserved|worn bad|
|10|worn bad|worn bad|
|11|good|good|

В RAM у XNandPs кодировка другая:00 good,01 worn,10 reserved,11 factory bad.
Путать RAM и flash нельзя. Generic Linux/U-Boot способен учитывать reserved code,
если он задан в descriptor; у рассмотренных default descriptors он0, поэтому
явного сохранённого reserved code нет, а reserved BBT blocks при записи обычно
остаются11 и резервируются RAM-логикой после scan.

**Подтверждено офлайн:** legacy raw bitmap имеет:

| Блок | Main offset | Code | XNandPs meaning |
|---|---|---:|---|
|2043|0x0ff60000|01|reserved|
|2044|0x0ff80000|01|reserved|
|2045|0x0ffa0000|01|reserved|
|2046|0x0ffc0000|00|factory bad|
|2047|0x0ffe0000|00|factory bad|

Остальные raw entries11. В новых Linux payload все2048 entries11.
Это **не свидетельство пяти физических bad blocks**. Ранее сообщённые пользователем
«четыре bad blocks» без адресного протокола нельзя приравнивать ни к пяти non-good
entries, ни к двум factory-code entries. Истинная физическая карта требует
корректного ECC/status чтения и интерпретации происхождения таблицы.

Особенно опасно, что Linux разместил новые BBT именно в2046/2047, которые legacy
bitmap считает factory-bad. Их последующая запись может уничтожить остатки BBM;
это исторический риск, а не действие текущего этапа.

## 3. Конкретные ошибки индексации standalone — код и офлайн replay

В Xilinx nandps2022.2 `XNandPs_SearchBbt()` читает первые страницы последних4 блоков
линейно: **2047,2046,2045,2044**.

Но в `XNandPs_WriteBbt()` переменная Block сначала2047, а цикл делает:

```c
for (Index = 0; Index < Desc->MaxBlocks; Index++) {
    Block = (Block - Index);
    /* choose block unless bad/factory bad or occupied by other BBT */
}
```

Реальные кандидаты: **2047,2046,2044,2041**, а не последние четыре линейно.
Если2047/2046 factory-bad, primary выбирается2044, mirror пропускает2044 и
попадает2041. Офлайн replay `tools/nand_bbt_stage2.py` и unit test воспроизвели
именно эти адреса из дампа. Это сильное объяснение происхождения legacy пары,
но identity исходника с бинарником FSBL2018 не доказано.

В `XNandPs_MarkBbt()` ещё одна граница:

```c
BlockIndex = NumBlocks - MaxBlocks - 1;
for (Index = 0; Index < MaxBlocks; Index++, BlockIndex++) { ... }
```

Для2048 блоков резервируются2043–2046. Два заводских code00 сохраняются bad,
остальные три приобретают reserved code01. Это совпадает с наблюдаемым bitmap.

**Следствие по коду:** следующий линейный поиск не видит mirror2041. Наличие
primary не делает запуск беззаписным: ReadBbt при отсутствующем mirror вызывает
WriteBbt для восстановления зеркала. Поэтому «таблица уже существует» не является
достаточным основанием разрешить reboot. При таком алгоритме повторное размещение
mirror вне search window может повторяться при каждой инициализации.

## 4. Поиск, создание, обновление по слоям

### BootROM — документация

UG585 описывает поиск BBT в последних4 блоках, версии primary/secondary и
fallback к OOB markers. ROM выполняет только чтение. Точное runtime применение
layout/версий на этой плате не измерялось. Source ROM не получен.

### FSBL / XNandPs2022.2 — source

`InitNand → XNandPs_CfgInitialize → InitBbtDesc/ScanBbt → ReadBbt`.
Для ONDIE используются signature+4/version+20, иначе+8/+12. Search линейный.
ReadBbt копирует более новую таблицу в устаревшую; если одной нет — создаёт mirror;
если нет обеих — ScanBbt сканирует markers, записывает primary/mirror и резервирует
область. WriteBbt стирает выбранный блок и программирует таблицу. UpdateBbt
увеличивает8-битные версии и пишет обе таблицы. Ошибки индексации — выше.

В нескольких ветках ReadBbt возвращаемое значение XNandPs_Read перед ConvertBbt
не проверяется. Обнаруженная сигнатура сама по себе не доказывает корректное
чтение bitmap; новый diagnostic reader обязан проверять все return/status.

### U-Boot2022.2 — source

`zynq_nand_probe → nand_scan_tail → nand_scan_bbt → search_read_bbts/check_create`.
Для Micron on-die descriptors+4/+20, last4, CREATE/WRITE. Без on-die — generic
layout+8/+12. Search идёт2047→2044. В check_create возможны запись недостающей
копии, синхронизация версий, создание обеих по markers; при bitflip return
таблица может переписываться (scrub). Неисправимая ECC делает прочитанную копию
invalid и запускает повторный выбор/создание. mark_bbt_region может обновить
reserved codes, если descriptor требует их сохранения.

### Linux5.15 — source и предыдущий журнал

PL35x ставит NAND_BBT_USE_FLASH; в host-режиме применяются generic descriptors
signature8/version12. Scan выполняется при nand_scan, до обычного доступа к mtd.
Исходный журнал подтверждает, что Linux не нашёл подходящих таблиц и записал
новую пару0xffe0000/0xffc0000. Это произошло до первого обследования.
Новая RAM-карта резервирует служебный хвост, но на flash reserved entries могут
выглядеть11, поэтому bitmap all11 не гарантирует доступность всего массива.

## 5. Какие действия могут скрыто записать NAND

| Действие | Источник риска |
|---|---|
| обычный NAND boot/reboot | FSBL может чинить BBT до U-Boot prompt |
| первый U-Boot `nand info`, `nand bad`, `nand read`, `mtd list`/другая команда, probe NAND | DM init/scan может создать или обновить BBT |
| import/read environment из NAND при boot | может инициировать NAND backend/probe; default env не равен фактическому |
| Linux boot с enabled NAND, driver rebind, новый DT | nand_scan/BBT creation до открытия /dev/mtd |
| block_markbad / ошибки program/erase | marker и update BBT; сейчас запрещены |
| UBI attach | потенциальные recovery/metadata writes плюс непроверенный ECC; запрещён |
| sysfs stats уже работающего драйвера | нет нового probe/BBT по просмотренному path |
| локальные инструменты анализа | плату не открывают; безопасны для NAND |

Нельзя классифицировать команду как read-only только по её имени. printenv/version
после уже безопасно полученного prompt обычно не пишут array, но достижение
этого prompt через существующий NAND boot пока небезопасно.

## 6. Условия для дальнейшей карты bad blocks

1. Reader с отключёнными CREATE/WRITE/repair и записью MTD; читать физически,
   не skipbad, с правильной on-die ECC и per-page status.
2. Сохранить raw bitmap и corrected bitmap каждого BBT с source/version/offset.
3. Отдельно вывести vendor reserved, factory-bad, grown-bad и Linux-reserved.
4. Сверить обе страницы BBM, обе legacy copies, Linux copies и статусы чтения.
5. Не выполнять markbad для согласования карты: это уже отдельная запись.

Local guard patch использует NAND_SKIP_BBTSCAN и clear MTD_WRITEABLE; применять
на плате сейчас запрещено, сам patch не решает on-die detection. Точная карта
«проверено аппаратно» на данном этапе остаётся не полученной.

Source: research/sources/nandps-2022.2/xnandps_bbm.[ch], linux-nand-bbt.c,
uboot-nand-bbt.c, linux-pl35x.c, uboot-zynq-nand.c. Commits и hashes приведены
в ECC_FINAL.md и source manifests.
