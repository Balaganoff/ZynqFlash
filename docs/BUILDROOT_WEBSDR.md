# Buildroot и программный WebSDR

## Состав базовой системы

Проект использует Buildroot 2026.08 source tree (`buildroot/upstream`, checkout commit `d5180309b1b66ef3b8eaccca70ad69be8e0729a1`; тег в логе clone был недоступен как commit и разрешался на этот pinned SHA) и внешний каталог `buildroot/external`, конфигурация `websdr_base_defconfig`, SHA256 `315b5ac69785b4997a69a1452a21a0e465aee7843a4c65b3fb5c7bf887596f9f`. Локальный Bootlin toolchain называется `armv7-eabihf--glibc--stable-2026.08-1`; GCC 15.3.0 зафиксирован в Linux source report. Ядро Xilinx Linux 5.15.36: commit `19984dd147fa7fbb7cb14b17400263ad0925c189`, U-Boot Xilinx ref `xlnx_rebase_v2022.01_2022.2` commit `b31476685debf5512ed0d4e8000fa5167a22f530`, embeddedsw ref `xilinx_v2022.2` commit `5330a64c8efd14f0eef09befdbb8d3d738c33ec2`. eRadioSDR source commit `ba5c15b0b90769ebef9562bc251f3f947fab6b32`. Целевая архитектура ARMv7-A/Cortex-A9, hard-float, glibc. Базовый образ включает BusyBox, mdev, сетевую конфигурацию и Dropbear SSH. Точные Buildroot symbols и kernel fragments находятся в указанных каталогах, а версии исходников — в `research/sources/*-revision.json` и Git refs вложенных upstream деревьев.

Для новой воспроизводимой сборки сначала изучить отчет Stage2 и сохранить hash конфигураций. `zynqflash build` по умолчанию печатает команду; `--execute` запускает локальный `make` в отдельном output directory и не взаимодействует с платой. Сборка может скачать источники, если они не закэшированы. Один лишь успешный `make` не является тестом аппаратной загрузки.

## Физическая загрузка и постоянная система

Buildroot была запущена сначала из RAM FIT для проверки Ethernet, SMP и rootfs без NAND-перезаписи. Позднее Linux UBI/UBIFS был подготовлен для `mtd1`, после чего отчёты Stage 9/10 фиксируют NAND root и cold boot без SD. Текущая rootfs reported `ubi0:rootfs` UBIFS. Изначальные ограничительные guarded-kernel эксперименты и более поздняя установка описаны в [PHYSICAL_RAM_TEST.md](../reports/PHYSICAL_RAM_TEST.md), [STAGE6_NAND_PREPARATION.md](../reports/STAGE6_NAND_PREPARATION.md), [NAND_INSTALL.md](../reports/NAND_INSTALL.md).

## eRadioSDR

В проект интегрирован оригинальный eRadioSDR upstream commit `ba5c15b0b90769ebef9562bc251f3f947fab6b32`, включая штатную архитектуру UI/backend. HTTP слушает 8073; WebSocket/transport и административный путь описаны в Stage11 отчётах. `WEBSDR_TEST_SOURCE=1` предоставляет маркированный программный режим при отсутствии physical ADC/RF. Настройка частоты, полосы и UI protocol может проверяться, но sample stream не является измерением RF.

Admin UI, повторное подключение клиента, конфигурация и автозапуск проходили физические проверки согласно `STAGE11_2.md`, `STAGE11_WEBSDR.md`, `STAGE11_DEPLOYMENT.md`. Не выводить из доступности HTTP, что все расширения/радиофункции работают.

## SDR/FPGA статус

В исследовании Stage5/11 зафиксирован SDRDMA v11 и фиксированная DDR reserve. Отчёты описывают тестовый raw stream, но RX тракт с реальным АЦП, RF, звук и TX не подтверждены. TX не следует включать без отдельной RF/электрической/регуляторной проверки. FPGA manager state `operating` не устанавливает идентичность или функциональную совместимость bitstream.

## LED и профили

Stage11.3 реализует программное управление D2, D3 red, D3 green по подтверждённым MIO; сигналы EN1–EN9 не переключаются. LED pattern показывает состояние software, не hardware health. Будущие назначения receiver/analyzer/transceiver/smart-home должны включать отдельные сервисы и hardware permissions, не менять базовый kernel/boot chain.

## Stage 11.2 детализация и оставшиеся границы

- `/admin` — штатная KiwiSDR-derived admin page; `/admin/` возвращает 404 из-за относительных URL. Admin WebSocket authentication сначала не проходила, потому что test mode пропускал normal `pvt_NET()` и локальный IPv4 discovery. Test path исправили так, чтобы обнаруживать local interface без DNS/NAT/внешних network maintenance действий. `S98websdr` теперь ждёт `eth0` IPv4 до 30 секунд; после cold reboot HTTP/assets вернулись. Browser DOM/WebSocket после этого конкретного холодного старта повторно не проверялся.
- Ранее через Firefox проверены admin интерфейс и сохранение одной admin setting, частота/режим/полоса, waterfall floor, громкость и bookmark. Это frontend/browser-side state где указано; bookmarks/normal receiver settings лежат в cookies/browser state, а admin config на сервере.
- Два параллельных клиента держали SND/WF websockets, отключение одного не оборвало второй, 5 минут теста прошли без reconnect/supervisor restart. App VmRSS был около 31–32 MiB. Это ограниченный интервал, не доказательство отсутствия долгосрочной утечки.
- FSK и NAVTEX UIs открывались, но original sample assets `FSK.test.12k.au` и `NAVTEX.test.12k.au` отсутствовали, поэтому decoding data test не делался. Нельзя заполнять пропуски случайными samples.
- Профили `sdr`, `analyzer`, `transceiver`, `home`, `diagnostic` оставались черновиками с activation disabled; операционного profile manager нет. Наличие встроенных frontend bookmarks не тождественно переключению назначения всей платы.
- LED controller определяет клиента по установленному TCP connection к порту 8073, а не по receiver protocol/authentication. Поэтому admin или другой socket на порту может включить client pattern. `sdr_processing` доступен как API state, но без ADC не эмитится.
