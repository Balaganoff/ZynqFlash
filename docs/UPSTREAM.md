# Upstream projects / Первоисточники

| Component | Credits and license evidence |
| --- | --- |
| AMD/Xilinx Zynq and FSBL | Context and upstream source from AMD/Xilinx. License notices vary by file and version. The current upstream notices do not identify the factory-derived FSBL in this image. [Zynq-7000 guide](https://download.amd.com/docnav/documents/aem/user_guides-ug1025-zynq-secure-boot-gsg.pdf) · [AMD/Xilinx embedded software notices](https://github.com/Xilinx/embeddedsw/blob/master/license.txt) |
| Buildroot | The Buildroot developers and package maintainers. Buildroot uses GPL-2.0-or-later. Target packages retain their own licenses. [Buildroot manual and legal-info](https://buildroot.org/downloads/manual/manual.html#legal-info) |
| eRadioSDR v0911 | Евгений RV9C and upstream contributors. The author publicly agreed on the QRZ.RU forum to reuse the v0911 image in this project. This permission is not a blanket MIT/GPL license for other people's components or a substitute for their license notices. [eRadioSDR project](https://espradio.duckdns.org/eradiosdr/) |
| OpenZynqSDRApp and OpenZynqSDR_HW | Ilya Samokhin and upstream contributors. The application credits KiwiSDR by John Seamons and Christoph Mayer, OpenWebRX and CSDR by András Retzler, and other authors in per-directory notices. Software licenses vary by component, including GPL and MIT. The open hardware sources do not establish provenance of the exact v0911 bitstream. [Application licenses](https://github.com/iliasam/OpenZynqSDRApp/blob/develop/_LICENSE) · [Copyright notices](https://github.com/iliasam/OpenZynqSDRApp/blob/develop/_COPYRIGHT) · [Hardware sources](https://github.com/iliasam/OpenZynqSDR_HW) · [Project article by Ilya Samokhin](https://habr.com/ru/articles/898490/) |
| Linux | Linus Torvalds, Linux contributors and AMD/Xilinx maintainers. The kernel uses GPL-2.0-only with the Linux syscall exception as documented upstream. [Xilinx Linux COPYING](https://github.com/Xilinx/linux-xlnx/blob/xlnx_rebase_v5.15_LTS_2022.2/COPYING) |
| U-Boot | Wolfgang Denk and U-Boot contributors. U-Boot as a whole is GPL-2.0-or-later subject to per-file licensing. The vendor U-Boot binary in this image needs its matching source and configuration. [U-Boot license policy](https://github.com/u-boot/u-boot/blob/master/Licenses/README) |
| UBI and UBIFS | Linux MTD contributors, including Artem Bityutskiy and Adrian Hunter. UBIFS is part of the Linux kernel. [UBIFS documentation](https://docs.kernel.org/filesystems/ubifs.html) · [UBIFS source and copyright](https://github.com/torvalds/linux/blob/master/fs/ubifs/super.c) |

## eRadioSDR project address / Адрес проекта eRadioSDR

Current project address, recorded on 2026-12-07: [https://espradio.duckdns.org/eradiosdr/](https://espradio.duckdns.org/eradiosdr/). The former project address was `https://espradio.ru/eradiosdr/`. Historical download URLs in audit reports and artifact provenance refer to the locations used at the time of those downloads.

Актуальный адрес проекта, зафиксирован 07.12.2026: [https://espradio.duckdns.org/eradiosdr/](https://espradio.duckdns.org/eradiosdr/). Прежний адрес — `https://espradio.ru/eradiosdr/`. Исторические ссылки на скачивание в отчётах и сведениях о происхождении файлов указывают адреса, использованные во время получения этих файлов.

## Distribution status / Статус распространения

The tested image uses the v0911 vendor boot inputs and a factory-derived FSBL. The eRadioSDR author has publicly agreed to reuse of the v0911 image; the original components remain credited to their authors. Separate redistribution obligations for the factory-derived FSBL, U-Boot, Linux, Buildroot packages and other third-party binaries must still be checked. The project does not claim authorship or exclusive rights over those components. A package-level notices and corresponding-source bundle for distributed builds should be provided. See the [local assembly procedure](SD_INSTALLER_1.0.md).

Проверенный образ использует загрузочные компоненты v0911 и FSBL из заводской цепочки. Автор eRadioSDR публично согласился на использование образа v0911 в этом проекте. Авторство исходных компонентов остаётся за их разработчиками. Разрешение автора eRadioSDR не заменяет требований лицензий к заводскому FSBL, U-Boot, Linux, пакетам Buildroot и другим сторонним бинарным файлам. Для распространяемых сборок необходимо проверить соответствующие лицензии и предоставить требуемые уведомления, конфигурации и исходники. Проект не заявляет авторских прав на сторонние разработки. [Локальная сборка](SD_INSTALLER_1.0.md).
