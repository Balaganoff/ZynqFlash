# Stage 7 — установка Buildroot в NAND

Дата проверки: 05.11.2026. Итог этой сессии: **установка не начата; NAND/SD не
изменялись и плата не перезагружалась**.

## Цель и фактическое состояние

Подключение выполнено по SSH к `root@192.168.1.53` с проверкой ключа из
`logs/stage5-hostkey-known_hosts`. Read-only команды подтвердили:

- `hostname`: `websdr`; Linux `5.15.36-xilinx-v2022.2`.
- cmdline: `root=/dev/ram0 rdinit=/init`; активная система загружена в RAM.
- `/proc/mtd` содержит заголовок без MTD-разделов, `/sys/class/mtd` пуст.
- SD `mmcblk0` и разделы обнаружены, но не смонтированы.
- Следовательно, текущий runtime не предоставляет NAND write/read интерфейс.
  Включать MTD/PL353 и выполнять обычную NAND-загрузку нельзя считать
  read-only: известный код раннего загрузчика и NAND probe может создавать или
  обновлять BBT.

Полный вывод сохранён в `logs/stage7-readonly-snapshot.txt`.

Ни UART, ни U-Boot в этой сессии не использовались. Никакого reboot/reset,
FPGA изменения, UBI attach, SD mount или NAND-команд не выполнялось.

## Подготовленные образы и суммы

Хеши сверены по `images/stage6/SHA256SUMS`.

| Файл | Размер | SHA256 | Назначение / статус |
|---|---:|---|---|
| `images/stage6/websdr-stage2-ram-only.itb` | 7,904,868 B | `0e0942b074bd6f3bad33a82f476b92aecc2e7d17b22b5e99fede84a7cda18da3` | RAM FIT, его DT отключает NAND; не NAND boot image |
| `images/stage6/zImage-ubi-ram-test` | 4,594,248 B | `291c87f4e5cc2e8c396ef4115da70e8bf94023ad3e904f8e86ec883d28e9c45f` | ядро с UBI/UBIFS; собрано локально, QEMU SSH gate не пройден |
| `images/stage6/websdr-nand-disabled-ram-test.dtb` | 14,951 B | `dc6d90face1eccf8bd4568e6d672a222336e01aaf73fe8af5f8c52a95119cc14` | безопасный RAM DT без NAND; несовместим с NAND root mount |
| `images/stage6/buildroot-minimal-initramfs.cpio.gz` | 3,294,291 B | `bd0789c877a8d805bd15d547ca8c180fc657ab18a2c66bf635bd484b7d0a8064` | RAM initramfs, не постоянный rootfs |
| `images/stage6/buildroot-minimal.provisional.ubifs` | 5,713,920 B | `897e676c5621963cc478ea59ceaf7841fb287fdedbd91bce5e47e4291efee27e` | provisional UBIFS; внутренние 3085/3085 node CRC прошли |

UBIFS собран с min I/O 2048, LEB 126976, `max LEB count=1984`, zlib. Это
предварительная геометрия форматирования, а не подтверждённые параметры UBI
для физического контроллера этой платы. Проверка CRC не равна attach/mount или
физическому ECC/readback тесту.

Исходные NAND backups находятся в `backups/2026-11-04/`; все четыре суммы
manifest повторно проверены успешно. Дамп включает main+OOB, но не является
достаточным corrected/ECC-aware recovery образом. Оригинальные файлы не
менялись.

## NAND-карта и ECC

Текущая physical bad-block карта не получена: работающая система не содержит
MTD NAND device. Две исторические пары BBT конфликтуют и не заменяют актуальный
снимок. Поэтому точная таблица PEB для UBI и точный physical erase/write plan
сейчас отсутствуют.

Совместимость ECC BootROM → установленный FSBL → установленный U-Boot → Linux
не доказана для текущих бинарников. Известные исходники показывают различные
пути on-die ECC и controller ECC; точное соответствие исторических исходников
содержимому NAND и runtime Micron feature/status не измерено. Никакой ECC/OOB
режим для записи в этом отчёте не назначается.

Ранее составленная ёмкостная оценка (boot window blocks 0–31, tail reserve
2032–2047, nominal UBI между ними) остаётся проектной гипотезой. Она не является
подтверждённой разметкой и не должна использоваться как адресная команда.

## Решение о первой записи

**NO-GO, включая попытку записи только rootfs.** Для такой записи необходимы
как минимум подтверждённая ECC/write path и корректная карта блоков: иначе
можно затронуть BBT или сформировать нечитаемый UBI даже при сохранении boot
area. Кроме того, нет испытанного независимого запуска/recovery через SD Boot
или JTAG, а новая UBIFS rootfs ещё не прошла UBI attach/mount тест даже в QEMU.

Условия пользователя разрешают NAND-операции, но также требуют не стирать
исходную загрузочную область без альтернативного испытанного способа загрузки.
Сейчас отсутствует именно необходимая техническая база безопасно ограничить и
проверить операцию; разрешение на риск не подтверждает неизвестные ECC и PEB.

## Что безопасно сделано и что остаётся

**Сделано:** read-only SSH снимок текущего runtime; offline SHA256 проверка
backup; локальные сборки kernel/UBIFS; offline UBIFS node CRC аудит; локальный
suite 8/8. QEMU гостевая система доходит до DHCP/Dropbear, но host-forward SSH
banner timeout воспроизводится также на прежнем Stage 2 образе, поэтому успешный
UBIFS mount не доказан. Подробности — `reports/STAGE6_NAND_PREPARATION.md`.

**Безопасно дальше без смены состояния платы:** уточнять image metadata и
готовить локальные reader/bootloader сборки при наличии точных исходников и
board hardware description; проверять backup tooling офлайн.

**Не выполнять сейчас:** `nand erase/write/scrub`, `nandwrite`, `ubiformat`,
`ubiattach`, `saveenv`, MTD probe, обычный reboot в неизвестную NAND boot chain,
загрузку старого SD image, а также запись SD. Эти действия либо меняют flash,
либо могут инициировать BBT update до диагностического prompt.

Для перехода к установке нужно получить независимый recovery boot (проверенный
SD strap/image или JTAG loader), read-only ECC-aware карту NAND с page status и
адресными bad blocks, подтвердить точную схему записи/чтения ECC в текущем
загрузчике/контроллере и пройти UBI/UBIFS mount/readback на тестовой RAM/Linux
сборке с NAND-enabled DT и явной BBT-политикой. После закрытия этих ворот можно
составить воспроизводимый план записи rootfs вне boot area и проверить его
обратным чтением прежде чем менять boot selection.

## Статусное уточнение (2026-11-06, 20:03 MSK)

Эта запись исправляет устаревшие формулировки выше: после первоначального
отчёта были выполнены действия Stage 7. Плата была перезагружена через SSH и
UART перехватил autoboot на приглашении U-Boot. Затем на SD ext4 временно
скопирован `/root/buildroot-ubi.img` (11,272,192 B, SHA256
`1aed8bdb6656ac6d8c5c3119c1d5746e55b57c3b155f6626872e4708ba99804b`);
SD была синхронизирована и отмонтирована. Это изменение SD не является
форматированием. NAND erase/write, UBI attach, saveenv и FPGA-команды не
выполнялись. Физический Buildroot сейчас был загружен в RAM; последний
зафиксированный UART результат — U-Boot 2022.01 prompt после reboot.

В рабочем каталоге появилась инструкция AGENTS.md, ограничивающая этап
действиями Stage 2: запрещает дальнейший reboot, NAND probe/reinitialization,
UBI attach и flash операции до новой авторизации. С момента её получения
аппаратные команды остановлены. Ранее выбранный диапазон NAND и on-die ECC
нельзя считать подтверждённым планом записи: `reports/ECC_FINAL.md` и
`reports/BBT_FINAL.md` указывают на неразрешённые противоречия raw/OOB,
ECC/BBT и повторных чтений; сохранённые дампы не являются полным корректным
ECC-aware восстановительным образом. Поэтому NAND-программирование не готово.

Артефакты, сохранённые локально: `build/stage7/fit/websdr-stage7-nand-diagnostic.itb`
(8,099,140 B, SHA256 `eb25e512dabf33830196d65c99ac39523a10078a1e9ecc5549719c3a4d58dd13`),
`images/stage7/buildroot-ubi.img` (11,272,192 B, SHA256 выше), UART-логи
`logs/stage7-uart-sd-reboot.bin` и `logs/stage7-prewrite-uart.bin`. Текущую
загрузку Buildroot с NAND и возврат после reset ещё не выполняли.

## Stage 8 diagnostic build and RAM-transfer attempt (2026-11-06)

- Updated `AGENTS.md` from stale Stage 2 restrictions to the explicit Stage 8
  scope. The Stage 8 driver guard sets `NAND_SKIP_BBTSCAN`, clears
  `NAND_BBT_USE_FLASH`, and clears `MTD_WRITEABLE` before MTD registration.
  This prevents the Linux PL35x probe from creating/scanning/repairing flash BBT
  and exposes the MTD read-only. It does not alter Micron ECC implementation.
- Built guarded kernel from the pinned Xilinx Linux 5.15.36 tree and existing
  Stage 6 config. `build/stage8/zImage-guarded`: 4,788,176 B,
  SHA256 `b6dd705fcbffcafc93d7603922a9fb0a41cd64b739cb14509553ddd902408354`.
  Source patch was removed/restored after build; saved Stage 6 zImage hash still
  matches its original file.
- Added static `mtd-ro-audit` and existing Buildroot `nanddump`, `mtdinfo`, and
  `ubiattach` to a RAM initramfs. No erase/program utilities were added. The
  UBI attach is only allowed after runtime confirmation that the MTD partition
  is write-protected; Xilinx Linux UBI source switches such an MTD to `ro_mode`.
- Stage 8 FIT local `mkimage -l` and all embedded SHA256 checks passed:
  `build/stage8/fit/websdr-stage8-guarded.itb`, 8,414,828 B,
  SHA256 `76ce997326a500656c88609ca357cf3e6bf11c9618711f0377c4d05eabd6248f`.
- Confirmed U-Boot `loady` support via `help loady`. Initial upload handshake
  revealed that U-Boot requests Enter after switching to 921600 baud. The
  corrected sender completed all data blocks; UART log contains 8,221 ACKs for
  8,218 data blocks plus protocol ACKs. Final YMODEM termination did not match
  the sender's expectation, and the board stopped responding to UART commands
  at both 115200 and 921600. Thus RAM FIT transfer is **not verified by U-Boot
  `iminfo`**, and `bootm` was not run. No reboot was issued to avoid another
  uncontrolled FSBL/BBT initialization.
- No Stage 8 NAND command, UBI attach, erase, or program was issued. NAND state
  and SD state were not changed during this attempt. `logs/` contains the
  guarded build, FIT, YMODEM, and bounded UART probe logs.

Current Stage 8 status: guarded diagnostic image is built and locally validated;
physical MTD registration, ECC reads, bad-block marker map, and read-only UBI
attach remain untested because UART console recovery did not complete. Do not
start NAND programming until these physical checks have succeeded.

### Stage 8 RAM transfer after user reset (2026-11-06)

After the user reset, UART capture reached the `Zynq>` prompt. The board had
booted FSBL from NAND, programmed FPGA, and entered U-Boot 2022.01. The guarded
FIT was then sent with `loady 0x08000000 921600`; the sender received ACKs for
all 8,218 YMODEM data blocks and exited successfully. Host-side FIT SHA256
remains `76ce997326a500656c88609ca357cf3e6bf11c9618711f0377c4d05eabd6248f`.

The transfer is not yet proven complete as a U-Boot image: after YMODEM the
console emitted no readable prompt or `loady` completion text. Subsequent
bounded UART captures at both 115200 and 921600 returned zero bytes, and SSH
and ping to 192.168.1.59 timed out. `iminfo` and `bootm` were not verified or
issued. The image was addressed to RAM at `0x08000000`; no NAND/SD write or
UBI operation was performed by this attempt. Board state after transfer is
unknown; a further hardware reset is needed to regain a known boot state.

The same reset's stock Ubuntu boot log again contained the Linux PL35x
messages writing BBT copies at `0x00000ffe0000` and `0x00000ffc0000`. This is
an automatic side effect of the normal NAND-boot/Ubuntu boot path, not an
explicit host NAND command. Avoid further stock Ubuntu NAND probes; the guarded
FIT must first be confirmed with U-Boot `iminfo`, then booted and checked for
the intended read-only/no-BBT-scan behavior.

The subsequent user reset was also captured late: U-Boot auto-booted the
existing SD-based Ubuntu FIT. The UART log again reports two missing BBT
copies, a full bad-block scan, and writes at `0x00000ffe0000` and
`0x00000ffc0000`. SSH is reachable on `192.168.1.59` and reports the stock
5.15.36 Xilinx kernel. This is another automatic BBT rewrite caused by
uninterrupted stock boot; no explicit NAND command was sent. Further testing
must interrupt U-Boot before Linux starts.

After that reboot, the guarded FIT was transferred a second time using YMODEM
at 921600 baud. All 8,218 data blocks were ACKed, but the UART again produced
no readable completion prompt, and neither 115200 nor 921600 returned data to
subsequent console probes. Two CAN bytes were sent as a protocol cancellation
attempt; no response followed. Network ping/SSH also remained unavailable.
This transfer is not verified; `iminfo` and `bootm` were not run. The user
announced another physical reset, but the armed 115200 UART capture observed
no bytes during its 180-second window, so no reset was confirmed by telemetry.
The YMODEM helper now supports `loady <addr>` at the existing 115200 baud to
avoid the baud-switch recovery ambiguity; that path has not yet been run on
hardware. No NAND/SD write, UBI operation, or FPGA change was performed by
these attempts.

### Guarded FIT physically booted (2026-11-06)

The no-baud-switch YMODEM transfer completed at 115200. U-Boot reported
`Total Size = 0x0080666c = 8414828 Bytes`, returned to `Zynq>`, and
`iminfo 0x08000000` verified the FIT and all three SHA256 subimages. `bootm
0x08000000#conf-ram` successfully started the guarded Linux 5.15.36 Buildroot
initramfs. The boot log shows a 1 GiB memory map, two online Cortex-A9 CPUs,
UART console, GEM0 link at 1 Gbit/s, FPGA manager `operating`, and Dropbear
started. Buildroot assigned `192.168.1.53/24`; root SSH works. Root is RAM
`rootfs` (initramfs); no SD filesystem is mounted. The kernel command line
still contains the old `root=/dev/mmcblk0p2`, but the FIT ramdisk boots as PID 1.
The SD remains physically inserted, so boot independence with card removed has
not been tested.

Guarded-kernel MTD evidence:

- `/proc/mtd` exposes `mtd0` `boot-area` (32 MiB) and `mtd1` `ubi` (223.1 MiB).
- `mtdinfo -a` and `MEMGETINFO` report `Device is writable: false` and
  `flags=0x0000` for both partitions. The driver patch clears `MTD_WRITEABLE`.
- No `Bad block table not found`, `Scanning device`, or BBT-write message occurs
  in the guarded kernel boot log. The PL35x driver sets `NAND_SKIP_BBTSCAN`,
  clears `NAND_BBT_USE_FLASH`, and Linux core source falls back to marker reads
  for `MEMGETBADBLOCK` when no RAM BBT is present.
- `/usr/sbin/mtd-ro-audit` scanned all exposed eraseblocks: 256 + 1785 = 2041
  blocks; 0 marker-bad, 0 unsupported, 0 ioctl errors. This is only the Linux
  marker result for the two exported partitions. Seven tail blocks are outside
  the DT partitions, and this result does not reconcile historical U-Boot/legacy
  BBT semantics; do not treat it as a complete authoritative physical BBT map.
- DT specifies `nand-ecc-mode = "on-die"`; live sysfs reports ECC strength 4,
  step 512. The pinned Micron driver source selects its on-die read path for
  this mode. ECC failure counters were initially 0. Four pages at physical
  offset 0 matched the raw+OOB capture's main-data SHA256
  `e1e2cf4afe4353ec6017ace94ab5194a41be6bf16e51e16cd0999e4129de1859`; page
  data at physical offset `0x800000` also matched its capture hash
  `37ae0245918f46f9dac6d65eb01c0324f3819d9195e03bc6b6656e6d449513d5`.
  However, every read of page index 4096 (offset `0x800000`) increments
  `mtd0/ecc_failures` by 1; that page's saved OOB is all `0xff`. Its main bytes
  agree with the capture, but this is an ECC-failing page, so the Linux output
  cannot be treated as a general ECC-safe NAND read path yet. It did not create
  ECC failures in `mtd1` during the recorded UBI scan.
- A read-only `ubiattach /dev/ubi_ctrl -m 1` explicitly logged
  `MTD device 1 is write-protected, attach in read-only mode`; it failed before
  attaching because image sequence numbers conflict: PEB 1152 has
  `1086671775`, expected `1568318239` (errno 22). `/sys/class/ubi` has no
  attached `ubi0` afterward. No formatting, erase, or write operation was run.
  MTD1 ECC failure counter remained 0. This confirms UBI's read-only gate works,
  while the existing partition is not a clean single-sequence UBI image.

Memory-size discrepancy: the stock U-Boot banner during the captured boot says
`DRAM: ECC disabled 512 MiB`, while the guarded DT advertises address range
`0x00000000–0x3fffffff` and Linux reports `MemTotal: 1026244 kB`. This matches
the user's physical 1 GiB observation and the earlier Linux result, but the
U-Boot view remains 512 MiB. The FIT was loaded at `0x08000000`, below either
limit. Do not assume U-Boot can safely load above 512 MiB until `bdinfo` and its
actual bank list are captured; the 1 GiB Linux map is not a full DDR stress
test.

Current result: guarded RAM Buildroot is physically running and remotely
accessible; NAND is kernel-advertised read-only. Full bad-block reconciliation,
ECC-clean whole-device read, UBI image reconstruction, and any NAND install
remain blocked. Relevant evidence: `logs/stage8-ymodem-115200.bin`,
`logs/stage8-iminfo-115200.bin`, `logs/stage8-bootm-uart.bin`,
`logs/stage8-runtime-audit-uart.bin`, `logs/stage8-runtime-details-uart.bin`,
`logs/stage8-badblocks-uart.bin`, `logs/stage8-known-page-read.bin`,
`logs/stage8-pagewise-ecc-uart.bin`, `logs/stage8-ubiattach-readonly-uart.bin`,
and `logs/stage8-post-ubi-uart.bin`.

## Stage 9 preparation (2026-11-06)

The board is again at U-Boot after a controlled SSH reboot from the guarded
Buildroot (`logs/stage9-ram-buildroot-reboot-uart.bin`). U-Boot is 2022.01,
build date 2022-09-20; its environment CRC is bad and defaults are active.
Read-only `printenv` shows `bootcmd=run distro_bootcmd`, targets `nand jtag
mmc0 mmc1 ...`, `bootcmd_nand` loading a script from `script_offset_f=0x9c0000`,
and a helper `ubifs_boot` that is not called by the default `bootcmd_nand`.
U-Boot supports `ubi part`, `ubifsload`, and `bootz`. `bdinfo` lists only 512
MiB (`0x00000000–0x1fffffff`) and reserves the SDR window
`0x1f400000–0x1f5fffff`; do not place U-Boot payloads above its reported RAM.
The physical-reset boot previously fell through to SD Ubuntu, so an
autonomous no-SD path is not yet proven. No U-Boot environment was changed or
saved.

Verified backups before the authorized `mtd1` installation:

- Existing raw+OOB source files still pass `backups/2026-11-04/SHA256SUMS`.
- New ECC-path logical main-area capture of current `mtd1`: 233,963,520 bytes,
  SHA256 `7f19c31b700d15c0d944109697074a1af62bed75fe8b7c883b4dadf7b11dfbaa`,
  from `dd if=/dev/mtd1 bs=2048`; remote exit 0 and `114240+0` records in/out.
  MTD1 `ecc_failures` remained 0 after the complete read. This backup contains
  corrected main data only, without OOB; the independent original raw+OOB files
  remain preserved.
- Current boot-area mtd0 flags are `0x0` and no writes have been attempted by
  the Linux diagnostic session.

The existing rootfs candidate is geometry-compatible with live MTD1: MTD
eraseblock 131072, writesize/min-I/O 2048, OOB 64; partition size 233,963,520
bytes = 1785 PEBs. The `ubinize` image uses PEB 128 KiB, min-I/O/subpage 2048,
VID header offset 2048, volume `rootfs` (dynamic, 16 MiB, autoresize); its
11,272,192-byte file is 86 PEBs. UBIFS is 10,665,984 bytes (84 LEBs), `-m
2048 -e 126976 -c 1785`; the offline audit reports 4473/4473 valid node CRCs.
The files and Stage 7 checksum manifest pass SHA256. Live UBI geometry observed
in the prior attach error also had VID offset 2048 and data offset 4096.

Physical range guard: MTD1 starts `0x02000000` (eraseblock 256) and ends
exclusive at `0x0ff20000` (eraseblock 2041). Thus only blocks 256–2040 can be
addressed through MTD1; blocks 2041–2047, including 2046/2047, are outside the
partition. MTD0 is blocks 0–255, `0x00000000–0x02000000`, and must remain RO.
The planned formatter is `ubiformat /dev/mtd1 -f /tmp/buildroot-ubi.img -y`
from a separately RAM-booted kernel, only after runtime checks show mtd0
non-writable, mtd1 writable, BBT scan disabled, and on-die ECC active.

At the time this preparation section was first written, a separate kernel build
was in progress from the pinned Xilinx Linux tree. It
retains `NAND_SKIP_BBTSCAN` and `bbt_options=0`, removes only the driver's
global MTD read-only mask, and relies on the DT `read-only` property on `boot-area`
to keep mtd0 protected. A new RAM initramfs includes the target ARM `ubiformat`,
`ubimkvol`, `ubiupdatevol`, and `ubidetach`; the existing Stage 8 image remains
unchanged. These artifacts have not yet been booted or exercised on hardware.

## Stage 9 — actual MTD1 install and NAND-root boot (2026-11-06)

### Before write: evidence and gates

- The stock Ubuntu board boot was not used for this operation. From U-Boot, the
  Stage 9 FIT was loaded over UART YMODEM at 115200 to `0x08000000`; transfer
  size `8,513,896` (`0x81e968`) bytes. U-Boot `iminfo` verified SHA-256 for
  kernel, DTB, and initramfs; `bootm 0x08000000#conf-ram` started guarded Linux
  5.15.36 from RAM.
- `build/stage9/zImage-mtd1-write-guarded`: 4,787,808 bytes,
  SHA256 `27b6562543ab9f49172a4af651628db8112b224d9c6210dd76ffc0b4621feaa6`.
  Kernel config SHA256 `52e981b3ce66c384c55909b049faa1ba76fd61b2de105c760ff505ed06b83bf5`.
  The PL35x patch SHA256 is
  `33f5800d97d9f88dcafe8e7557199173753c1f8534727af560206e3ecafdcffc`.
- FIT: `build/stage9/fit/websdr-stage9-mtd1-write.itb`, 8,513,896 bytes,
  SHA256 `c711a0970044a1d559f837e145ea26dd81d02a786383173250401626c05e001f`.
  FIT subimage hashes are recorded in `build/stage9/fit/SHA256SUMS`.
- The rootfs UBI image was not rebuilt: `images/stage7/buildroot-ubi.img`,
  11,272,192 bytes, SHA256
  `1aed8bdb6656ac6d8c5c3119c1d5746e55b57c3b155f6626872e4708ba99804b`.
  The target copy in RAM at `/tmp/buildroot-ubi.img` had the same hash. Original
  raw+OOB backup remains intact (SHA256
  `924ad1a07e7e241713b7b311b887db4151426821b20b7b9d4c2f538f3c0125a0`); the
  ECC-path main-only pre-install MTD1 backup remains intact (233,963,520 bytes,
  SHA256 `7f19c31b700d15c0d944109697074a1af62bed75fe8b7c883b4dadf7b11dfbaa`).
- Live `mtdinfo -a` on the guarded RAM kernel reported:
  - mtd0: `0x02000000` bytes, 256 eraseblocks, 128 KiB block, min-I/O 2048,
    OOB 64, `flags=0x0`, `Device is writable: false`.
  - mtd1: `0x0df20000` bytes, 1785 eraseblocks, 128 KiB block, min-I/O 2048,
    OOB 64, `flags=0x400`, `Device is writable: true`.
  - Physical coverage: mtd0 blocks 0–255; mtd1 blocks 256–2040, byte range
    `[0x02000000, 0x0ff20000)`. Blocks 2041–2047 are not in either writable
    partition; in particular 2046/2047 are outside the `ubiformat` target.
- Runtime ECC reports strength 4, step 512 on Linux; DT says on-die ECC. The
  guarded PL35x source sets `NAND_SKIP_BBTSCAN` and `chip->bbt_options = 0`;
  boot dmesg has no Linux BBT scan/update messages. `mtd1/ecc_failures=0` and
  `mtd1/bad_blocks=0` before formatting. This is the Linux driver mode used by
  `ubiformat`; no raw `nandwrite` or arbitrary OOB path was used.
- Two pre-format Linux ECC-path reads of mtd0 returned the same main-area
  SHA256 `97c2323b7c6e6923bb411829b685f7f0c73f88da126617f2b217368c55f1c007`.
  This is the reference for the post-operation unchanged check.

### Format, volume, and rootfs verification

The sole destructive command was:

```sh
ubiformat /dev/mtd1 -f /tmp/buildroot-ubi.img -y
```

It returned exit status 0. The log `logs/stage9-ubiformat.log` records 1785
eraseblocks, from relative eraseblock 0 through 1784, formatted on mtd1. This
partition-relative range is exactly physical blocks 256–2040. No `ubiformat`,
erase, or program command targeted mtd0 or the seven unpartitioned tail blocks.

Then `ubiattach /dev/ubi_ctrl -m 1` succeeded. `ubinfo -a` found one dynamic
volume `rootfs` (ID 0), no bad or corrupted PEBs, 1785 good PEBs, and 40 PEBs
reserved for bad-block handling. The image's autoresize flag expanded the
volume from 133 to 1741 LEBs (210.8 MiB). Live UBI geometry was PEB 131072,
LEB 126976, min-I/O 2048, VID offset 2048, data offset 4096.

`mount -t ubifs ubi0:rootfs /mnt/nand-root` succeeded. `/sbin/init` was
executable. SHA256 values from the mounted volume matched local Stage 7 source
files for `/sbin/init` (`5a3e560ccdb42659d6412c6c544a8e6b800ea423481f02e47685812e557b8c8b`),
the initial `/boot/zImage` (`291c87f4e5cc2e8c396ef4115da70e8bf94023ad3e904f8e86ec883d28e9c45f`),
and `/boot/websdr.dtb` (`dcc5fc80cab2b0c199f5223bfb31759bcc17389029e280919608b491dda79464`).
The initial image kernel was not the newly built write-guarded kernel, so it was
replaced through the mounted UBIFS with `build/stage9/zImage-mtd1-write-guarded`
after verifying the transferred file hash. The final `/boot/zImage` hash is
`27b6562543ab9f49172a4af651628db8112b224d9c6210dd76ffc0b4621feaa6`.

A persistent test file `/etc/stage9-nand-persistence` was created on UBIFS,
`sync` completed, and its SHA256 is
`14de2747981f5c5b93a6e9ad91643248271f13256417968c196552681d603a75`.
After a reboot and a new NAND-root boot, the file and hash remained present.
The SSH key in `/root/.ssh/authorized_keys` matched the host key used by
`as-mac` but originally had UID/GID 1000:1001; it was corrected to 0:0 with
directory mode 0700 and file mode 0600. SSH key login then succeeded.

### NAND-root boot and live checks

The test reboot ran the original FSBL/U-Boot. U-Boot's compiled default
environment had a bad CRC. In U-Boot RAM only (no `saveenv`), a temporary MTD
map was set to `nand0:32m(boot-area)ro,0xdf20000(ubi)`. U-Boot listed those
exact two partitions, with boot-area read-only, then `ubi part ubi` attached
the 223 MiB partition. `ubifsls /boot` found the kernel and DTB; `ubifsload`
loaded the 4,787,808-byte kernel at `0x02000000` and 15,223-byte DTB at
`0x03000000`. Temporary U-Boot bootargs were:

```text
console=ttyPS0,115200 clk_ignore_unused earlycon ubi.mtd=1 root=ubi0:rootfs rootfstype=ubifs rootwait rw
```

The volatile U-Boot command sequence was:

```text
setenv mtdids nand0=nand0
setenv mtdparts mtdparts=nand0:32m(boot-area)ro,0xdf20000(ubi)
mtdparts
ubi part ubi
ubifsmount ubi0:rootfs
ubifsload 0x02000000 /boot/zImage
ubifsload 0x03000000 /boot/websdr.dtb
setenv bootargs console=ttyPS0,115200 clk_ignore_unused earlycon ubi.mtd=1 root=ubi0:rootfs rootfstype=ubifs rootwait rw
bootz 0x02000000 - 0x03000000
```

`bootz 0x02000000 - 0x03000000` booted Linux from NAND. The kernel mounted
`ubi0:rootfs` as `/` with `rw`; no SD filesystem was mounted. The live root
includes `/boot/zImage`, the DTB, `/sbin/init`, and the persistence file.

Post-boot SSH checks confirmed:

- `uname`: Linux 5.15.36 Xilinx Buildroot; online CPUs `0-1`.
- `MemTotal=1026248 kB` (1 GiB physical map).
- root mount: `ubi0:rootfs / ubifs rw`; `/proc/mounts` contains no `mmcblk` mount.
- GEM0 `eth0` is UP/LOWER_UP at `192.168.1.53/24`; Dropbear key login works.
  DHCP did not lease an address, so the image's static address was used.
- MTD flags remain mtd0 `0x0` (RO), mtd1 `0x400` (RW). mtd1 ECC failures 0,
  bad_blocks 0. UBI reports 0 bad and 0 corrupted PEBs.
- After formatting, before reboot, two more ECC-path mtd0 reads retained the
  reference SHA256 above. After NAND-root boot, one further mtd0 read also
  matched it. Read-induced `mtd0/ecc_failures` changed (the known problematic
  page is counted); it is not evidence of a write. mtd1 failure count stayed 0.
- The persistence-file SHA above was verified again after reboot.

### Exact limitations / next gate

The board is now running Buildroot with its root filesystem on NAND and SSH
available. Automatic power-on boot and a cold boot with the SD physically
removed are both verified below. The saved/default environment still has bad
CRC and U-Boot uses its compiled defaults; `saveenv` was not used. The only
NAND change for Stage 10 was the one-page boot script write at `0x009c0000`.

### Stage 10 automatic boot preparation (2026-11-07)

See [STAGE10_BOOT_SCRIPT.md](STAGE10_BOOT_SCRIPT.md) for the captured U-Boot
default boot flow, guarded Stage 8 runtime check, `boot.scr`, hashes, and NAND
write/readback record. The board was rebooted into the guarded RAM
FIT and the current script slot (`0x009c0000..0x00a00000`) was read through the
Linux ECC path: 262144 bytes were all `0xff`; `mtd0/ecc_failures` stayed at 0.
Blocks 78–79 were good in the guarded Linux marker scan. Binary analysis of the
extracted U-Boot partition, byte-identical to that partition in the raw NAND
backup, recovered the compiled NAND environment ranges at `0x00e00000` and
`0x00e40000` (each `0x20000` bytes). They do not overlap the script window.
The script has since been installed and automatic boot verified both with the
SD inserted and after the user physically removed it and cold-powered the
board. UART and SSH evidence, including hashes, is in
[STAGE10_BOOT_SCRIPT.md](STAGE10_BOOT_SCRIPT.md). On the SD-removed start,
UBIFS performed journal recovery and then mounted the NAND root successfully.

U-Boot's `mtd list` reports its NAND ECC capability as 1 bit per 2048-byte
step, unlike Linux's on-die strength 4 per 512-byte step. Stage 9 proved U-Boot
could read and boot the existing UBI image, but that alone did not prove
write-format compatibility. In Stage 10 U-Boot's ordinary NAND path wrote the
single script page and read it back byte-for-byte; this validates that exact
U-Boot-written script page. It does not establish compatibility for Linux
programmed NAND data or future UBI updates.

The guarded Linux kernel demonstrably suppresses its own PL35x BBT scan/update.
The original FSBL and U-Boot still initialize NAND during reset; prior audit
logs show other unguarded Linux boot paths can rewrite physical BBT blocks
2046/2047. The Stage 9 `ubiformat` scope excluded those blocks, and no explicit
erase/program command addressed them, but their contents were not re-read
after the original FSBL/U-Boot startup. Do not claim that every boot-chain
component is BBT-write-free or that blocks 2046/2047 are physically unchanged.

Principal logs: `logs/stage9-kernel-build.log`,
`logs/stage9-fit-build.log`, `logs/stage9-fit-ymodem.bin`,
`logs/stage9-fit-iminfo.bin`, `logs/stage9-bootm-ram.bin`,
`logs/stage9-mtd-gate-audit.bin`, `logs/stage9-ubiformat.log`,
`logs/stage9-reboot-to-uboot.bin`, the `logs/stage9-uboot-*.bin` command logs,
and `logs/stage9-nand-boot-uart.bin`.

## Earlier NAND BBT updates observed on unguarded boots (pre-Stage 9)

UART after the user's reset showed the stock Ubuntu boot. Its Linux 5.15.36 log
reported `Bad block table not found for chip 0` twice, then `Scanning device for
bad blocks`, followed by `Bad block table written to 0x00000ffe0000, version 0x01`
and `...0x00000ffc0000, version 0x01`. This is direct evidence the ordinary
Ubuntu PL35x probe automatically wrote its Linux flash BBT copies in physical
blocks 2047 and 2046 during startup. No `nand*`, `flash_erase`, `nandwrite`,
`ubiformat`, `ubiattach`, or explicit BBT command was issued from the host.
The system is Ubuntu on SD ext4 (`root=/dev/mmcblk0p2`), IP `192.168.1.59`;
read-only SSH identification confirms kernel `5.15.36-xilinx-v2022.2` and
1,026,256 KiB MemTotal. These observations do not establish the bytes' prior
contents or the correctness of the resulting BBT; no follow-up NAND probe was
performed at that stage. Treat blocks 2046/2047 as potentially rewritten.
No NAND data-area installation had yet been attempted at that stage.

The later reset captured in `logs/stage8-reset3-capture.events.jsonl` again
continued through stock Ubuntu boot and repeated the same two `Bad block table
not found` messages, full scan, and BBT writes at physical blocks 2047 and 2046.
This is another observed automatic rewrite during boot. The guarded Buildroot
FIT was subsequently booted from RAM; its log contains no BBT scan/write
messages, and its Linux MTD partitions were read-only. No explicit host NAND
write command was used in either path.
