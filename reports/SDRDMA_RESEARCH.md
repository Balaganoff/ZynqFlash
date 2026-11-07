# SDRDMA v11: аппаратный интерфейс и риски порта

Статус: source-level исследование исторического исходника и пассивная проверка
RAM-системы. На текущем Buildroot модуль не загружался, FPGA не перепрограммировалась.

## Источники

Исторический исходный код приложения извлечён из прежней системы:

- `research/initial-audit/extracted/home/ubuntu/OpenZynqSDRApp61v3/kernel_dma_driver/files/sdrdma_main.c`
- `.../sfifo.c`, `.../sfifo.h`, `.../kernel_dma_driver/sdrdma.bb`
- userspace `.../zynq/peri.cpp` и `.../zynq/ioctl.h`
- живой DT снимок `research/initial-audit/live.dts` и DT текущего RAM FIT `research/stage2/ram-boot.dts`.

SHA256 исходников: `sdrdma_main.c` `9bf7312ef2b25b75d9e657e3861aea9809dbe06215fc2d85a08264728466fd2a`;
`sfifo.c` `f85cf03621ff277c59faebb08935ef5e80394ebd9ac1ddece731f1f4dae6cb17`;
`sfifo.h` `462aaff557da2286b6c988ed00940cf2a2349659646d1bf3fa4fa02574d353b`.
(Полные digest также приведены в локальном `research/initial-audit/SHA256SUMS`.)

## Что делает v11

Модуль регистрирует `platform_driver` с `compatible = "openzynqsdr"`, требует
три IRQ и регистрирует обработчики sound, waterfall0, waterfall1. Device Tree
в текущем FIT уже создаёт платформенное устройство `openzynqsdr`, но самого
драйвера в kernel и модулей в rootfs нет: на физической RAM-системе `lsmod` пуст,
`/dev/sdrdma` отсутствует, platform device существует без `driver` symlink.

Этот интерфейс **не использует PL330 DMAengine или Linux DMA API**. FPGA как PL
master пишет fixed-address буферы в DDR; процессор читает их как I/O mapping
(`ioremap`/`memcpy_fromio`) после PL IRQ. В исходнике нет `dma_map_*`,
`dma_alloc_coherent`, `dma_set_mask*`, transfer descriptor или DMAengine API.
Поэтому `CONFIG_PL330_DMA` и CMA сами по себе SDRDMA не запускают. DMA mask
исторического интерфейса не задана; bus address width/HP-порт/адресная трансляция
должны подтверждаться XSA/bitstream или измерением. Все наблюдаемые адреса ниже
лежат ниже `0x20000000` (512 MiB), значит попадают и в диапазон прежнего U-Boot
bdinfo, и в фактическую 1-GiB DDR.

## Подтверждённая исходником геометрия

| Путь | Адреса и размер | Объём полезных данных |
|---|---|---:|
| Sound/status + ping-pong | base `0x1f400000`; state 32-bit; 2 массива по 3200 × 32-bit | `0x6404` = 25 604 B всего; каждый массив 12 800 B |
| Waterfall 0 | base `0x1f410000`; два 32-bit status word, затем 8192 × 32-bit | `0x8008` = 32 776 B |
| Waterfall 1 | base `0x1f420000`; такая же схема | `0x8008` = 32 776 B |
| Зарезервированная DDR | `0x1f400000–0x1f5fffff`, DT `no-map`, размер 2 MiB | содержит все три окна, остаётся большой незанятый хвост |

Интервалы окон не перекрываются: sound заканчивается `0x1f406404`, WF0 —
`0x1f418008`, WF1 — `0x1f428008`. `SOUND_BUFFER_LENGTH=200`, 8 каналов,
по I/Q 32-bit words: 3200 words, 12.8 kB на половину. Формат/масштаб/частота
отсчётов не определяются этими константами. Нельзя называть их 16-bit IQ без
описания HDL.

Логика IRQ в исходнике: sound IRQ читает state word (0/не 0), копирует одну из
двух половин в `kmalloc` staging buffer, ставит workqueue; worker копирует ещё
один item в трёхэлементный software FIFO. WF IRQ копирует один waterfall buffer,
если предыдущий ещё не был забран приложением. Это копирующая схема с несколькими
копиями на каждый sound block, а не zero-copy DMA.

**Cache:** зарезервированная `no-map` DDR не имеет обычного kernel linear mapping;
драйвер адресует её через `ioremap` и `memcpy_fromio`, что, по замыслу, избегает
обычного cache alias. Это не доказывает bus snooping/coherency: FPGA AXI путь,
барьеры памяти, порядок IRQ/write buffers и PL cache behavior не документированы.
Нужен Linux memory-barrier audit плюс тест с известным шаблоном/непрерывным потоком.

## IRQ и DT

Оба исторических DT содержат:

```dts
openzynqsdr {
    compatible = "openzynqsdr";
    interrupt-parent = <&intc>;
    interrupts = <0 29 1>, <0 30 1>, <0 31 1>;
};
```

Это GIC SPI hardware IDs 29, 30, 31 с флагом edge-rising. Linux virtual IRQ
номера зависят от IRQ domain и назначаются при boot; их нельзя без проверки
отождествлять с GIC hwirq. В Buildroot live DT узел присутствует, но строки
SDRDMA в `/proc/interrupts` нет, так как handler не зарегистрирован. Следующая
сборка должна сверить resource translation (`platform_get_irq`) и реальные
виртуальные IRQ по журналу после регистрации. DMAengine IRQ PS PL330 — отдельные
IRQ и к этим трём пользовательским PL IRQ не относятся.

## Userspace API

Устройство `/dev/sdrdma`, mode `0666`, ioctl ABI в `ioctl.h`: `RX_READ` (cmd 6)
и `WF_READ` (cmd 12), передача адреса userspace как `u32`, длина/результат.
Sound получает полный 12 800-byte block; WF0/WF1 — 32 768 bytes. В `peri.cpp`
freq/decimation/start-WF передаются SPI-командами через `/dev/spidev0.0`;
GPIO идёт через libgpiod. В сохранённом исходнике `fpga_start_rx()` и часть
функций DNA/signature являются stubs/закомментированы; `fpga_signature()`
возвращает compile-time 8 RX + 2 WF, а не читает FPGA. `sdrdma_main.c` реализует
только RX_READ/WF_READ, несмотря на ioctl definitions для RX_START/PPS/etc.
Следовательно, исходник из rootfs не является достаточным аппаратным register
specification и не доказывает, что опубликованный C++ app управляет той же
версией PL image, что сохранилась в NAND.

## Почему исходный модуль не загружался

Исходник нельзя считать production-ready портом:

- `kmalloc` state не обнуляется; `wf*_data_ready` используется без инициализации.
- `copy_from_user`/`copy_to_user` ошибки логируются, но выполнение продолжается;
  ioctl всегда возвращает 0, destination pointer не проверяется.
- Queue full в IRQ worker игнорируется: потери не считаются и не видны приложению.
- Shared global work item/state делает lifetime/повторную привязку хрупкими; remove
  не синхронизирует/cancel_work, не делает `iounmap`.
- Ошибочные unwind paths освобождают IRQ в неверном/неполном порядке.
- Нет `devm_*`, resource mapping, explicit memory region claim, versioned ABI,
  counters, overrun reporting или bounds/status checks.
- World-writable char device `0666` чрезмерно открыт для постоянной системы.

Для следующего кандидата нужно минимум: безопасный diagnostic IRQ-only модуль,
сначала считающий IRQ без запуска потока; затем отдельный исправленный capture
driver с `memory-region`, проверкой userspace buffers, counters/overflow, IRQ
quiesce и отказом при неизвестной версии PL. Не загружать legacy v11 напрямую
на live Buildroot.

## Статус доказательств

- **Подтверждено исходником:** compatible/IRQ, fixed address offsets, размеры,
  обработчики/копирования, ioctl ABI, SPI commands и недостатки реализации.
- **Подтверждено физически:** 1 GiB RAM, 2 MiB reserve в FIT, DT platform device
  `openzynqsdr`, FPGA manager `operating`; драйвера/устройства/SDRDMA IRQ нет.
- **Гипотеза:** PL непрерывно пишет capture buffers после соответствующей SPI
  конфигурации и сигналит rising-edge IRQ.
- **Не проверено:** FPGA AXI address/data format, active/routing IRQ in PL, sample
  rate, channel serialization, DMA coherency/ordering, sustained IQ, loss rate.

## Stage 5 build update

The passive observer has been built as an external module against the exact
local Xilinx 2022.2 kernel output, after generating full `Module.symvers` for
`CONFIG_MODVERSIONS=y`. Module SHA256 is
`45ec1d42003921f55f38ba4a56de9e0d332ec1e8b09daba6ad34789a080b25c9`; vermagic
matches `5.15.36-xilinx-v2022.2`. It is packaged in a separately verified RAM
FIT; at the time of this build note it had not yet been loaded. The later
physical observation and stream results below supersede that status. Historical
SDRDMA remains unsuitable for direct loading: its fixed-window copy ABI and
incomplete safety/lifetime handling make it unsuitable as a production driver.

## Physical observation addendum

The Stage 5 candidate kernel ran on hardware and the historical `openzynqsdr`
node mapped three IRQs to Linux virq 52/53/54 (GIC hwirq 61/62/63). Only index 0
was active, around 96 Hz. The source documents a status word at `0x1f400000`
and two sound windows each 3,200 32-bit words; a read-only probe following
that exact selection logic observed changing nonconstant frames. The archive
and the NAND/SD BootGen PL partition hash correlate, but the sample word format
and rate are still unknown.

A temporary queued read-only streaming driver was built from the historical
sound window/IRQ behavior. Its first removal path had a misc-device drvdata bug
and caused an oops; the driver was corrected, reloaded, and successfully
unloaded twice without an oops. A clean 60-second stream delivered 5,760 frames
at 96.06 frames/s with no sequence gaps, queue drops, or unstable copies. The
payload was 1,229,593 B/s (1.173 MiB/s); aggregate CPU busy time was 0.56% on
two CPUs. The source and SHA256 are in
`research/stage5/sdrdma-stream-ro/sdrdma_stream_ro.c` and
`reports/SDRDMA_PHYSICAL_TEST.md`. It is read-only and is a bring-up driver, not
yet a finished production driver. The historical v11 module remains unsuitable
for direct use because of its unsafe user-pointer, initialization, and teardown
paths.
