# Этап 2: техническое заключение NAND ECC

Дата:04.11.2026. **Новая диагностика платы не выполнялась:** весь этап — локальный
анализ сохранённых файлов, исходников и сборки. NAND/BBT, ОС и FPGA не изменялись.
«Окончательное» здесь означает заключение по доступным доказательствам, а не
выданный без испытания сертификат исправности всей NAND.

## 1. Результат по категориям доказательств

**Подтверждено экспериментом, офлайн:** программная модель PL353 точно воспроизвела
все байты прежнего Linux-чтения4 МиБ и его ECC-счётчики. Причина491 неверно
исправленного байта BOOT — применение host1-bit ECC к OOB другого формата.
Raw BOOT совпадает с сохранённым hybrid/SD BOOT, но весь raw NAND не является
готовым corrected logical backup.

**Подтверждено исходным кодом/документацией:** для этой Micron предусмотрена
on-die4-bit ECC с отдельным layout и status protocol; Linux host-ECC и on-die
форматы несовместимы. FSBL, U-Boot и Linux могут создавать/обновлять BBT при
инициализации, даже без явной команды записи. В standalone BBT есть конкретные
ошибки индексации, объясняющие наблюдаемые адреса — см. BBT_FINAL.md.

**Гипотеза:** данные NAND были записаны с on-die ECC, а Linux перешёл на host ECC
после отключения on-die либо иначе не согласовал состояние NAND. OOB и поведение
этой гипотезе соответствуют. Feature0x90 непосредственно на работающей плате
в этой сессии не читался.

**Не проверено:** фактический on-die feature/status во время каждого старого
чтения; точный source revision бинарного FSBL2018 и U-Boot; чтение всего массива
с подходящим on-die decoder; восстановление всего старого UBIFS; физическая карта
bad blocks; запуск диагностического ядра/восстановление на плате.

## 2. Точная модель контроллерной ECC

В PL353 host-режиме512 байт защищаются24 битами Hamming parity. Linux PL35x
инвертирует ECC-регистр, извлекает из OOB по3 байта для каждого512-байтного шага,
сравнивает два12-битных синдрома и при их взаимной инверсии переворачивает
вычисленный бит. Для2048+64 layout берёт12 байт OOB52–63.

Инструмент `tools/pl35x_model.py` независимо вычисляет parity по всем set bits
каждого512-байтного блока, воспроизводит инверсию и `pl35x_nand_correct_data()`.
Он использует только raw+OOB и ранее сохранённый host-read, без MMIO/платы.

Результат для8192 ECC-шагов первых4 МиБ:

| Исход | Количество |
|---|---:|
| Чистый синдром |2485|
| Перевёрнут бит main |491|
| Одиночный синдром ECC-байтов, main не изменён |12|
| Неисправимый по host-алгоритму синдром |5204|
| Несовпадающие байты модели с прежним Linux-read |**0**|

491+12=503, ровно прирост corrected_bits2→505. failed5204 ровно совпадает с
ростом ecc_failures0→5204. Контрольный вариант с перестановкой odd/even-синдромов
даёт980 несовпадающих байт и отвергнут. Это экспериментальное доказательство
причины и конкретного read path; модель **не является декодером Micron on-die**.
Результат: research/stage2/pl35x-model.json, тест синдрома — tests/test_stage2.py.

## 3. Схема ECC по стадиям загрузки

| Стадия | Подтверждено кодом/документацией | Не проверено на данной загрузке |
|---|---|---|
| BootROM | UG585: учитывает on-die devices, обходит контроллерную ECC для них; иначе контроллер1-bit. ROM читает NAND, не создаёт BBT | конкретные feature/ID checks ROM и runtime-selected режим |
| FSBL / XNandPs2022.2 | Onfi_NandInit для Micron2c:da задаёт feature0x90=08h, проверяет readback; затем ONDIE и controller bypass, иначе HW1-bit | бинарник содержит дату29.03.2018; тождество source2022.2 не доказано |
| U-Boot Zynq2022.2 | пытается включить on-die по ID2c:da, readback08h, controller bypass и on-die OOB layout; иначе host1-bit | точная локальная модификация бинарника и выбранная ветка runtime |
| Linux5.15 DT hw | PL35x1/512, ECC OOB52–63; механизм точно подтверждён офлайн-моделью и сохранённым read | feature0x90 до/после manufacturer init |
| Linux DT on-die | Micron driver выполняет отдельные on-die page/status операции, затем выключает feature | совместимость ID/ONFI detection с этой старой ревизией кристалла |

BootROM-основание: [AMD UG585 ECC Management](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/ECC-Management).
NAND boot/BBT read-only поведение описано в разделе NAND Boot UG585.
Не следует объявлять все строки таблицы экспериментально подтверждёнными режимами.

Для FSBL дополнительно найдены: `XNandPs_ReadPage()` проверяет NAND status FAIL,
выходит из status mode командой00h и читает данные; `XNandPs_CfgInitialize()`
вызывает ScanBbt. В просмотренном on-die U-Boot `read_page_raw_nooob()` просто
читает буфер и возвращает0, без проверки read-status FAIL. Поэтому один успешный
`nand read` в этой ветке не доказывает отсутствие неисправимых on-die ошибок.

## 4. Micron on-die: формат и включение

Источник — datasheet Micron m69a_2gb_ecc_nand Rev.R04/14, страницы42–44,47,100–103:
[оригинальный документ Micron на сервере TI](https://e2e.ti.com/cfs-file/__key/communityserver-discussions-components-files/791/MT29F2G08ABAEAWPIT.pdf).
Он относится к MT29F2G08ABAEAWP; не подменять его datasheet старой MT29F2G08AABWP.

**Подтверждено документацией:**4-bit correction/5-bit detection на512 main+4 spare
байта,8 parity-байт. OOB в каждой16-байтной четверти:0–1 reserved/BBM,2–3 metadataII
без ECC,4–7 metadataI с ECC,8–15 parity. Следовательно, ECC-области —8–15,
24–31,40–47,56–63; legacy BBT signature+4 и version+20 находятся в metadataI.

GET FEATURES: EEh с feature address90h,4 байта ответа. SET FEATURES: EFh/90h,
08 00 00 00 включает ECC,00 00 00 00 выключает. Это volatile state, не
программирование NAND array, но его изменение сейчас не разрешено. После READ
необходимо проверить READ STATUS70h, RDY и FAIL(bit0); bit3 — rewrite recommended.
После status вернуться в data mode00h. Рекомендация rewrite **не исполняется**
диагностическим reader. Полный полином/битовый порядок внутреннего decoder в
использованном datasheet не опубликован; произвольный BCH-декодер нельзя считать
подходящим только по числу correction bits.

Linux Micron support detection дополнительно требует ONFI, SLC, requirements4/8,
5-byte ID с low bits byte4=2, затем проверяет bit7 READID при включении ECC.
Старый Micron может поддерживать GET/SET FEATURES, но не этот READID-индикатор.
Простая замена DT hw→on-die без верификации detection не является доказанным исправлением.

`raw` в MTD/контроллере выключает внешний ECC path, но само по себе не доказывает
отключение ECC внутри Micron. Без feature90h/status provenance сохранённые OOB
нельзя объявлять гарантированно pristine physical parity.

Массив также нельзя заранее считать однородным: новые Linux BBT записаны через
host path, legacy области имеют другой layout; состояние on-die при записи Linux
BBT не измерялось. Нужно сохранять режим и результат **для каждой области/страницы**.
On-die FAIL на host-formatted странице не доказывает физическую неисправность.
Дополнительный офлайн эксперимент `bbt-ecc-formats.json` показывает: у новых BBT
все четыре host-синдрома нулевые на all-FF main, а legacy bitmap при host decoding
получает ложный data_flip в первом шаге. Нулевой синдром на all-FF сам по себе
не доказывает формат кодирования или исправность блока.

## 5. Независимое сравнение полных дампов

`tools/nand_compare.py` и независимо GNU `cmp -l` дали одинаковые63 адреса и пары
байтов. Точная полная таблица: [NAND_DIFFS_STAGE2.md](NAND_DIFFS_STAGE2.md),
CSV/JSON: research/stage2/nand-differences.*. Адрес raw offset учитывает OOB,
main address — нет; для OOB отдельно указана колонка.

-61 main,2 OOB;63 страницы,60 блоков; ровно63 изменённых бита.
-34 перехода0→1,29 переходов1→0: это не последовательная операция программирования.
-В legacy32-МиБ boot-области:2 main+1 OOB; в первой UBI-области:30 main+1 OOB;
 во второй:29 main.
-BOOT3 194 200 байт в обоих captures идентичен canonical hybrid/SD BOOT.
-Четыре найденных BBT512-byte payload и их OOB идентичны между captures.
-Оба captures имеют длину276 824 064 и исходные сохранённые SHA256. Оригиналы
 не исправлялись и не заменялись.

Однобитовые raw-различия сами по себе не означают bad block. Возможны retention,
read noise или timing; это гипотезы, не установленные измерением причины.

## 6. Проверка CRC и пределы восстановления офлайн

**Подтверждено экспериментом:** legacy uImage header CRC верен, ожидаемый data
CRC=0x1a0ae66c. CRC первого raw payload=0x71e22535. В его диапазоне лишь два
varying main бита; проверены все4 комбинации между captures, ни одна не даёт
ожидаемый CRC. Значит, простая мозаика двух сохранённых чтений не восстанавливает
даже этот известный kernel payload.

В UBI найдены1787 EC headers, без ошибок EC CRC; валидны таблицы двух rootfs.
Дополнительный scanner `tools/nand_ubifs_crc.py` проверил424461 кандидатов UBIFS
nodes в физических UBI payloads каждого capture:421520 CRC-valid,2941 invalid.
2916 invalid адресов общие для обоих; по25 invalid адресов уникальны для каждого.
Два UBIFS superblocks (0x03641000 и0x0db61000) проходят CRC в обоих captures.

CRC одной копии позволяет выбрать более согласованный вариант для50 varying
main-байтов. Эти кандидаты сохранены отдельно в
research/stage2/crc-resolved-differences.json; дампы не модифицированы. Это локальное
CRC-обоснование выбора, **не ECC-декодирование и не восстановление всей ФС**.
Остаются13 varying байтов без такого решения и устойчиво CRC-invalid узлы.
Scanner учитывает физически присутствующие, включая устаревшие, nodes;
его счётчики не равны числу повреждённых живых файлов.

## 7. Можно ли прочитать корректно без изменения NAND array?

**Подтверждено кодом/документацией:** да, on-die correction выполняется при чтении
в cache/register и не требует program/erase массива. Можно получить physical main
с correction, сохранив bad-block позиции и отдельную status-карту. Но конкретный
успешный полный corrected backup данной платы **не получен**: выполнение reader,
смена volatile ECC и NAND reprobe сейчас запрещены. Имеющиеся raw-копии и canonical
BOOT проверены как сохранённые артефакты; весь массив не объявляется восстановимым.

## 8. Конкретный алгоритм следующего чтения

Это спецификация будущего read-only reader; сейчас он на плате не запускался.

1. Единственный владелец контроллера. Никакого прямого MMIO параллельно Linux MTD.
   Использовать разрешённый диагностический RAM kernel/monitor с отключённым
   auto-BBT; аппаратно обеспечить WP# при доступности, отдельно проверить схему.
2. До любых изменений прочитать5-byte READID, ONFI/model/requirements, feature90h,
   сохранить controller configuration. Проверить2c:da,2048/64,2048 блоков.
3. Обойти controller ECC, прочитать GET FEATURES90h. Если on-die выключена,
   включать её только после отдельного разрешения на такой диагностический тест,
   проверить readback и не трогать OTP bits. Не вызывать generic BBT scan/repair.
4. Читать по физическим page0..131071, не skipbad. После00h/address/30h дождаться
   RDY/tR_ECC, прочитать70h status, сохранить весь статус; FAIL=1 помечать ошибкой,
   не считать выдаваемые байты корректными.00h возвращает read-data mode.
5. Считать2048 main и64 OOB; отдельно фиксировать, что OOB получен с on-die mode,
   поэтому это не pristine physical raw. Ничего не refresh/markbad/erase/program.
6. Для доказанно host-formatted страниц предусмотреть отдельное чтение с on-die
   disabled и проверенной PL353 ECC; переключение только в согласованном monitor,
   без reprobe/BBT scan. Не применять host correction ко всему массиву автоматически.
   Для неоднозначных страниц сохранить оба результата и статусы как unresolved,
   а не выбирать «успешный» режим по одному нулевому синдрому. Повторить corrected
   main чтение в установленном для региона режиме и сравнить хэши каждого page/block. Создать
   sidecar physical-page/status/BBM/BBT map; пропущенные страницы не сдвигать.
7. Проверить canonical BOOT, header/partition checksums; legacy uImage header/data
   CRC; EC/VID/volume records и UBIFS node CRC. FAIL/status имеют приоритет над
   совпадением хэшей. CRC/sha не заменяют ECC и проверку адресации.
8. Только после согласования BBT строить logical skipbad boot image и UBI-volume
   reconstruction; хранить physical corrected и logical представления отдельно.
9. Завершить тест возвратом исходного volatile состояния, если это согласовано;
   сохранить log, hashes и все исходные captures. Это не разрешение на запись array.

Локальный prototype patch `research/stage2/patches/pl35x-readonly-no-bbt.patch`
добавляет NAND_SKIP_BBTSCAN, выключает flash BBT и снимает MTD_WRITEABLE. Это
только защита от BBT/media writes; он **не чинит on-die detection**, не скомпилирован
как ядро и не проверен аппаратно. Нельзя применять его как завершённый ECC driver.

## 9. Закреплённые исходники

- Linux-Xilinx19984dd147fa7fbb7cb14b17400263ad0925c189:
  pl35x-nand-controller.c, nand_micron.c, nand_base.c, nand_bbt.c.
- U-Boot-Xilinx b31476685debf5512ed0d4e8000fa5167a22f530:
  zynq_nand.c и nand_bbt.c.
- embeddedsw5330a64c8efd14f0eef09befdbb8d3d738c33ec2:
  zynq_fsbl/nand.c и9 nandps source/header files в research/sources/nandps-2022.2.

Прямые ссылки на закреплённый официальный код:
[Linux PL35x](https://github.com/Xilinx/linux-xlnx/blob/19984dd147fa7fbb7cb14b17400263ad0925c189/drivers/mtd/nand/raw/pl35x-nand-controller.c),
[Linux Micron](https://github.com/Xilinx/linux-xlnx/blob/19984dd147fa7fbb7cb14b17400263ad0925c189/drivers/mtd/nand/raw/nand_micron.c),
[U-Boot Zynq NAND](https://github.com/Xilinx/u-boot-xlnx/blob/b31476685debf5512ed0d4e8000fa5167a22f530/drivers/mtd/nand/raw/zynq_nand.c),
[XNandPs BBT](https://github.com/Xilinx/embeddedsw/blob/5330a64c8efd14f0eef09befdbb8d3d738c33ec2/XilinxProcessorIPLib/drivers/nandps/src/xnandps_bbm.c).

Ссылки и SHA — в manifests research/sources. Главные новые проверяемые выводы —
точное воспроизведение ложной host-коррекции и алгоритма размещения legacy BBT;
разрешения на аппаратный эксперимент/запись из них автоматически не следуют.
