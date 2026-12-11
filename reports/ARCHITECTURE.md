# Автономная платформа Zynq-7010: архитектура и реализация

Статус04.11.2026: проект, подтверждённая конфигурационная заготовка Buildroot,
но не прошитая и не испытанная новая ОС. Историческая карта DEVICE.md сохранена в Git; аппаратные сведения см. в [docs/HARDWARE.md](../docs/HARDWARE.md),
основное ограничение — NAND_ECC.md. Нынешний Linux/WebSDR сохранён работоспособным.

## 1. Текущая загрузочная цепочка

```mermaid
flowchart TD
    A[BOOT_MODE = 0x4: NAND] --> B[BootROM / NAND FSBL]
    B --> C[Hybrid BOOT: PL payload и U-Boot 2022.01]
    C --> D[SD FAT: boot.scr и uEnv.txt]
    D --> E[SD design_1_wrapper.bit: fpga loadb]
    E --> F[SD image.ub: Linux 5.15 + Linux DT]
    F --> G[SD mmcblk0p2: Ubuntu ext4 root]
    G --> H[SDRDMA v11 и WebSDR]
    I[Legacy NAND Linux3.14 и две UBI rootfs] -. сейчас не используются .-> C
```

Доказательства: BOOT_MODE прочитан, сырой BOOT совпал с hybrid, разобраны его
заголовки, SD-скрипты и FIT, Linux cmdline/root mounts. FSBL взят из прежнего
NAND-образа согласно сохранившемуся make-hybrid.py; остальные компоненты — из SD
контейнера. Скрипт действительно меняет длину FSBL и контрольные суммы заголовков.
Это анализ файлов и текущего состояния; последовательность исполнения первых
стадий и фактическое U-Boot environment ещё не сняты UART boot log.
BOOT_MODE определяет latched straps, а не исключает все варианты предыдущего
JTAG/multiboot вмешательства. Начальный FSBL/PL требует проверки при контролируемом boot.

Полная карта имеющихся NAND-содержимых:32 МиБ legacy boot/env/kernel,
144 МиБ прежняя rootfs,80 МиБ upgrade-rootfs. В Linux5.15 эта таблица разделов
не объявлена. Новый проект не должен считать конец NAND свободным.

## 2. Контракт автономности

При отсутствующей, повреждённой или несовместимой SD плата обязана:

1. Загрузить kernel, DT и минимальную rootfs из NAND.
2. Поднять Ethernet и SSH с постоянными ключами/идентификатором.
3. Предоставить технический профиль, информацию о состоянии и журнал ошибок.
4. Прочитать конфигурацию из отдельного persistent volume либо применить
   заводские defaults при его недоступности.
5. Не ждать mmcblk0p2/rootwait и не запускать зависимый от SD сервис в цикле.

Полноценный тяжёлый SDR/анализатор без SD не гарантируется этим контрактом.
Если он понадобится, его минимальный bundle и зависимости должны войти в NAND
и пройти измерение размера/нагрузки. «Умный дом» может быть небольшим базовым
профилем без Python при наличии требуемой аппаратной периферии.

## 3. Debian, Ubuntu и Buildroot

| Критерий | Debian armhf | Текущая Ubuntu armhf | Buildroot |
|---|---|---|---|
| Удобство исследования | apt, готовые инструменты | уже работает, максимальная совместимость с текущим SDR | инструменты нужно включать в образ |
| Ресурсы | можно минимизировать, но остаётся general-purpose userspace | сейчас rootfs3,4 ГиБ; firmware632 МиБ, dev stack | только выбранные компоненты; размер определяется сборкой |
| NAND256 МиБ | возможен тщательно урезанный вариант, сопровождение сложно | текущий образ не помещается | соответствует модели полного embedded image |
| Обновления | пакеты и их интеграция | пакеты и их интеграция | полные согласованные образы/bundles, собственная стратегия A/B |
| Аппаратные драйверы | всё равно нужны board kernel/DT/SDRDMA | уже есть старое Xilinx-ядро | собственные board patches/config и сборка модулей |
| Воспроизводимость | требует фиксации repositories/versions | текущая система имеет историю изменений | централизованные configs, source hashes и toolchain; нужна собственная дисциплина |
| Основной выбор | резервная среда разработчика на SD | сохранить как эталон для сравнения | целевая NAND-база |

Debian13 имеет armhf installation guide: [официальное руководство](https://www.debian.org/releases/trixie/installmanual).
Ubuntu поддерживает armhf-пакеты, но это не означает готового образа для данной
платы: [Ubuntu architecture/support FAQ](https://wiki.ubuntu.com/Security/FAQ).
Buildroot генерирует toolchain, rootfs, kernel и bootloader и не является пакетным
менеджером целевой платы: [Buildroot manual](https://buildroot.org/downloads/manual/manual.html).

Не предлагается переносить Ubuntu kernel modules в произвольное Debian/Buildroot
ядро или копировать Ubuntu libc в другую libc-среду.

## 4. Хранение и разметка

### NAND: предварительная схема физического пространства

До согласования ECC/BBT это **не flash-план и не разрешение на стирание**.

| Диапазон main, конец исключён | Размер | Назначение |
|---|---:|---|
| [0x00000000,0x02000000) |32 МиБ| raw boot/recovery chain, точные поддиапазоны после исследования environment |
| [0x02000000,0x0fe00000) |222 МиБ| новая UBI-область базовой ОС |
| [0x0fe00000,0x10000000) |2 МиБ| неприкосновенный резерв хвоста: нынешние BBT/bad-block evidence |

Все границы кратны128 КиБ. Отказ от прежнего16-МиБ boot-бюджета обусловлен
найденными legacy DT/kernel/environment областью и BBT: ничего не перекрывать
до согласованной миграции. Последние2 МиБ временно исключены целиком. Это
не универсальное решение резервирования BBT: существующий driver может выбирать
таблицы относительно master/chip, даже если MTD разбит на части. Семантику надо
зафиксировать кодом до изготовления UBI-образа.

Пример бюджета логических томов внутри222 МиБ raw UBI:

| Том | Бюджет | Формат |
|---|---:|---|
| fit_a / fit_b |16 МиБ каждый| kernel+DT+минимальный initramfs, static volumes |
| rootfs_a / rootfs_b |48 МиБ каждый| SquashFS через ubiblock, read-only |
| config |8 МиБ| UBIFS, редкие атомарные изменения |
| recovery |24 МиБ| самостоятельный kernel+initramfs, static volume |
| state |1 МиБ| контролируемый формат загрузочного состояния; реализация ещё выбирается |
| Остаток |около61 МиБ raw до overhead| bad blocks, UBI metadata/reserve, рост |

Сумма бюджетов161 МиБ не равна необходимым физическим PEB. Для фактически
наблюдаемой геометрии и data offset4096 LEB=126976; окончательный образ считать
в целых LEB с UBI overhead и резервом плохих блоков. Никаких mkfs/ubinize размеров
нельзя брать от геометрии subpage512. UBI нужен для wear/bad-block управления;
UBIFS — для изменяемых данных, а не raw boot.

Размеры являются ограничениями проекта; после сборки rootfs48 МиБ/FIT16 МиБ
могут потребовать пересмотра. Копии bootloader и состояние A/B должны учитывать
BootROM NAND skip-bad semantics, а не только обычные MTD offsets.

### SD: предполагаемая целевая схема

При миграции с сохранением Ubuntu сначала использовать её свободные≈7,45 ГиБ
или отдельную карту. Не изменять текущие разделы без собственного backup и плана.
Для новой карты16GB:

| Раздел | Предложение | Назначение |
|---|---|---|
| p1 |256 МиБ FAT32| переносимые recovery/SD boot artifacts; NAND boot не должен от него зависеть |
| p2 |остаток ext4| versioned bundles, FPGA profiles, libraries, IQ, logs и пользовательские данные |

По возможности immutable bundles монтировать/открывать read-only, записи IQ и
большие журналы держать в отдельном writable каталоге с квотами/лимитами. FAT
не использовать как основное хранилище Linux-библиотек и изменяемых конфигураций.
Искать карту по UUID/метке, ограничивать ожидание и проверять bundle manifest.
Существующая FAT100 МиБ заполнена90%; очищать её автоматически сейчас нельзя.

### RAM и persistent configuration

`/tmp`, `/run`, временные DSP-файлы и ограниченные журналы — tmpfs. В текущей
Ubuntu `/tmp` находится на ext4, поэтому это требуется настроить явно.
Read-only база плюс `/persist` и адресные bind mounts предпочтительнее общего
непрозрачного overlay всего `/etc`. OverlayFS остаётся опциональным.

Постоянны: SSH host keys, authorized_keys, MAC/device identity, сетевые настройки,
калибровка, выбранный профиль и версия schema. Defaults находятся в rootfs.
Ошибки schema не должны блокировать SSH. Запись конфигурации атомарная, с fsync
и контролируемой частотой; системные журналы преимущественно RAM, snapshots —
по событию/запросу. Не хранить бесконечный journal в NAND.

## 5. Минимальный userspace и toolchain

Первый базовый образ: ARMv7 Cortex-A9, NEON/VFPv3 hard-float, glibc, BusyBox init
и mdev, DHCP/IP configuration, Dropbear, iproute2, ethtool, kmod, ограниченные
MTD-инструменты чтения, профильная конфигурация. Target Python не нужен для сети,
SSH, загрузки FPGA или запуска SDR; Python/pyserial остаются host-инструментами.
Для JSON-профилей предполагается небольшой C-менеджер либо jq, если dispatcher
будет shell; в текущей заготовке активирующий менеджер ещё не реализован.

Для первого переноса сохранить Xilinx5.15 аппаратный ABI и конфигурацию, затем
отдельно обновлять поддерживаемую ветку. Новый toolchain использует Linux5.15
headers: собирать с default headers новейшего ядра для старого target без проверки
нельзя. SDRDMA пересобирается с тем же kernel source/config/Module.symvers.

Источник Buildroot2026.08 получен из официального GitLab, commit
`d5180309b1b66ef3b8eaccca70ad69be8e0729a1`, находится в buildroot/upstream.
Это закреплённый базис исследования, а не утверждение, что он является последним
security release. Для production выбрать актуальный поддерживаемый maintenance/LTS
release и повторить checks. Источники Xilinx2022.2 и точные commits —
research/sources/*-revision.json.

`buildroot/external/configs/websdr_base_defconfig` прошёл Kconfig-проверку.
Проверено итоговое CPU=cortex-a9, FPU=neon, float ABI=hard, glibc, headers5.15,
BR2_REPRODUCIBLE. Это userspace/initramfs-заготовка: **kernel/U-Boot не включены,
система не собиралась, не загружалась и не прошивалась**. Не копировать DT ZedBoard:
распиновка, NAND, DDR и PL у WebSDR свои.

Воспроизводимость требует закрепить все исходники/patches/hashes, host-зависимости,
SOURCE_DATE_EPOCH, toolchain и package configuration. Приложение сейчас встраивает
текущую дату/hostname через CMake — это тоже нужно исправить. `BR2_REPRODUCIBLE`
сам по себе не делает произвольный сторонний код детерминированным.

## 6. Необходимые драйверы

| Группа | Основа |
|---|---|
| Базовая PS | Zynq clock/reset/pinctrl, Cortex-A9/GIC/cache/timers, DDR support |
| Recovery console | Xilinx PS UART/console |
| NAND | PL353 SMC/PL35x, NAND Micron, выбранная и проверенная ECC/BBT политика |
| Rootfs | MTD partitions, UBI/ubiblock, SquashFS, UBIFS, tmpfs/devtmpfs |
| SD | Arasan SDHCI/MMC, ext4, FAT |
| Сеть | GEM/macb и подходящий PHY; IPv4, DHCP userspace |
| SDR | SPI Cadence/spidev, GPIO cdev, FPGA manager/region, SDRDMA module |
| Наблюдение | XADC/IIO, watchdog после проверки recovery policy |
| По профилю | USB/CAN/I2C только после проверки физической разводки |

PL330 и generic Xilinx DMA не заменяют текущий SDRDMA. Последний использует
фиксированную DDR, IRQ и собственный ioctl ABI, а не dmaengine descriptors.
Не менять reserved memory на «автоматическую CMA» без изменения HDL/драйвера.

## 7. Перенос WebSDR

Текущий runtime: ARM32 PIE hard-float, /lib/ld-linux-armhf.so.3. Нужны crypt,
gpiod.so.2 (старый API1.x), zlib, gps.so.30, fdk-aac, unwind, curl, libstdc++,
libm/libgcc/libc. FFTW3f/threads и libconfig++ используются статически по CMake;
SQLite проверяется конфигуратором, HFDL опционально добавляет liquid-dsp/libacars.
Полный package inventory Ubuntu не является dependency list приложения.

Задачи cross-пакета:

- Убрать `/usr/lib/arm-linux-gnueabihf/...` и другие host absolute paths;
  использовать STAGING_DIR/sysroot и корректный pkg-config.
- Отделить host generators/minify от target binaries, запретить произвольные
  сетевые ExternalProject downloads при target build.
- Согласовать libgpiod API: закрепить1.x либо портировать вызовы на новую версию.
- Заменить DIR_CFG и DIR_SAMPLES, указывающие сейчас в SD FAT, на отдельные
  persistent config и optional samples; отсутствие samples не ломает базу.
- Упростить curl/transitive libs; не переносить автоматически GSSAPI/LDAP/dbus
  только потому, что они загружены текущей Ubuntu-сборкой.
- Strip/debug symbols хранить раздельно; UI уже встраивается в EDATA_EMBED.
- Сохранять kernel/DT/bitstream/ioctl ABI в одном compatibility manifest.

Nginx/Apache, Node.js/npm, target CMake/GCC/git, unattended upgrades и632 МиБ
универсального firmware-набора не нужны текущему пути SDR. GPS/decode extensions
выключать только после проверки реальных требований, не по отсутствию gpsd.
Текущая служба требует FAT; новая запускается только после успешной проверки
SD bundle и доступности правильных FPGA/driver ресурсов.

## 8. Сменные профили

| Профиль | Источник | Требования / ограничения |
|---|---|---|
| diagnostic | NAND | SSH, сеть, инвентарь; без активного PL/RF по умолчанию |
| SDR RX | SD, возможно минимальный fallback NAND | существующий RX bitstream, SDRDMA, WebSDR, SPI/GPIO |
| analyzer | SD | IQ/FFT/recording, измерение throughput и потерь |
| transceiver | будущий SD bundle | TX HDL, DAC/RF/PTT/duplex; текущее RX-оборудование TX не доказывает |
| home | NAND core + SD extensions | согласованные свободные GPIO/I2C/CAN, проверка уровней/выводов |

JSON-заготовки находятся в external overlay profiles.d; все имеют status=draft,
activation_enabled=false и незаполненные hashes. Это контракты, а не работающий
переключатель. Завершённый manifest должен фиксировать board revision, base/kernel
ABI, SDRDMA ABI, hashes PL/DT/application, ресурсы GPIO/memory/IRQ, start/stop и
безопасное состояние выходов. Нельзя одновременно делить SDR MIO32–39 с home.

Базовая система должна уметь работать PS-only, если это подтверждено для FSBL;
нейтральный безопасный FPGA bitstream ещё не создан. Нельзя считать штатный
майнинговый PL из старого BOOT автоматически безопасным универсальным профилем.

Первая реализация смены — выбор профиля при загрузке, без переустановки базы.
Live-switch — отдельный этап: остановить приложения, прекратить DMA, маскировать
IRQ, flush/cancel work, отвязать драйвер, изолировать PL, загрузить bitstream/DT,
проверить signature и привязать драйвер/службы. В просмотренном SDRDMA remove()
нет cancel_work_sync/iounmap; до исправления такое переключение неприемлемо.

## 9. Recovery и загрузочная стратегия

- FSBL/U-Boot и NAND rescue не должны зависеть от SD.
- A/B относится к согласованному kernel+DT+rootfs; испытание здоровья подтверждает
  новый слот, иначе возврат. Формат state и способ U-Boot доступа к UBI отдельно
  проверяются; файл в UBIFS не считать автоматически bootloader state.
- Bootloader environment не размещать по угаданному offset. Сейчас его backend
  и фактическое сохранённое содержимое не установлены.
- UART обеспечивает консоль U-Boot при исправных BootROM/FSBL/U-Boot, но не
  восстанавливает стёртый FSBL сам по себе. Для отказа первичной NAND-цепочки
  требуется доказанный SD-boot switch или JTAG. Это пока не проверено аппаратно.
- Текущие SD BOOT/FIT и hybrid BOOT сохранены. Подробный порядок — RECOVERY.md.

## 10. План реализации и критерии готовности

| Этап | Результат | Проверка / риск |
|---|---|---|
| 1. Обследование | отчёты, SSH/UART, полные raw+OOB и сравнения, код ECC/BBT | выполнено с отмеченными пробелами: полноценный U-Boot boot log, corrected backup и карта bad blocks не готовы |
| 2. NAND reader/recovery | read-only probe без auto-BBT writes, совместимый on-die path, согласованная карта | BOOT exact match, CRC uImage/UBIFS, восстановление доступа; никаких угадываний ECC |
| 3. Userspace prototype | Buildroot cpio с SSH/mdev/net, ключи и tmpfs | RAM/SD test boot, UART log, сеть; rootfs и kernel пока не NAND |
| 4. Kernel/DT/module | воспроизводимый Xilinx kernel, DT, SDRDMA | IRQ/IQ с контролируемым сигналом, стабильность under load |
| 5. WebSDR bundle | cross-build с зафиксированными зависимостями | UI/audio/WF, клиенты, offline DNS, samples optional |
| 6. NAND migration plan | точные offsets, backups, recovery, UBI image, ECC/OOB | предъявить пользователю и получить подтверждение первой erase/program операции |
| 7. Автономная NAND база | A/B+config, SD optional | boot без SD, повреждённая SD, power loss и rollback |
| 8. Profiles | RX/analyzer/home, затем TX при наличии аппаратуры | resource conflicts, restart/switch safety, DMA quiesce |

Главные риски: несовместимость on-die/host ECC, две BBT и автоматические записи
при probe, непроверенный способ восстановления FSBL, ложное отождествление
running сервиса с IQ, lifecycle SDRDMA, зависимости библиотек, ошибки питания
и износ хранилищ. Следующий конкретный этап — read-only NAND/recovery prototype,
а не изготовление и прошивка угаданного универсального образа.
