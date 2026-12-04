# ZynqFlash Installer 1.0 — Universal SD to NAND Installer

**English.** Offline Linux installation and recovery for Antminer S9 XC7Z010 control boards with 512 MiB or 1 GiB DDR. Automatic hardware and NAND layout selection, two Buildroot profiles, Developer and SDR, a bilingual web UI, English UART menu, backup and recovery with NAND readback. Earlier tests on 4D verified Developer and SDR installation and NAND boot. On 00 with AD9226, SDR installation, recovery, audio, waterfall and attenuator LEDs were verified. Cold RX can occasionally stall. Idle erase counts do not measure NAND page writes.

**Русский.** Автономная установка и восстановление Linux на Antminer S9 XC7Z010 с 512 МиБ или 1 ГиБ DDR. Автовыбор конфигурации и разметки NAND, две сборки Buildroot, Developer и SDR, двуязычный веб-интерфейс, английское UART-меню и обратная сверка NAND. Предыдущие испытания 4D подтвердили установку и загрузку Developer и SDR. На 00 с AD9226 подтверждены установка и восстановление SDR, звук, водопад и светодиоды. На отдельных холодных стартах RX может не запуститься. Замер стираний в простое не определяет число записей страниц.

See [hardware test report](../reports/INSTALLER_1_0_STAGE_REPORT_RU.md) and [upstream credits](UPSTREAM.md).
