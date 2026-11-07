# Восстановление и безопасные точки отката

Эта инструкция описывает только проверенные состояния и ручной план. Она не превращает исторические команды записи в безопасную универсальную процедуру. Конкретная карта должна быть повторно сверена для той платы и версии U-Boot, с которой ведётся работа.

## Текущие recovery точки

**Физически подтверждено:** UART 115200 8N1 и U-Boot prompt `Zynq>`; Buildroot rootfs доступна в NAND mtd1; автоматический NAND boot и cold boot без SD проходили; U-Boot вручную загружал zImage/DTB из UBIFS; SSH возвращался после reboot. Смотрите поздние записи в `reports/NAND_INSTALL.md`, `reports/STAGE10_BOOT_SCRIPT.md`, `reports/STAGE11_DEPLOYMENT.md`.

**Не подтверждено:** восстановление уничтоженного FSBL/первого загрузочного компонента через SD strap или JTAG; полное восстановление NAND из raw+OOB дампа с одинаковой логической/ECC интерпретацией; безопасная универсальная BBT rebuild; автоматический recovery сценарий ZynqFlash.

## Сбор диагностического состояния

1. Использовать `tools/uartctl.py` как единственный владелец UART; не запускать второй serial reader.
2. Сохранить ограниченный UART лог как raw bytes и `.events.jsonl`; не публиковать пароли/ключи.
3. Для SSH использовать host key с установленным fingerprint и strict checking. Не использовать `StrictHostKeyChecking=no`.
4. Снять hostname, kernel, `/proc/cmdline`, `/proc/mtd`, mounts, память, сети и свободное место; сохранить точную дату и SHA256 отчёта.
5. Не считать команды `nand info`, MTD probe или UBI attach безопасными на неизвестной конфигурации: ранние стадии и BBT поведение могут менять NAND. В текущей Linux-системе диагностировать только через проверенный guarded profile и правила `AGENTS.md`.

## Ручной запуск NAND root из U-Boot

Следующая последовательность соответствует фактически проверенному U-Boot 2022.01 и layout именно этого экземпляра. Она загружает rootfs с UBI и задаёт volatile bootargs. Она **не восстанавливает** повреждённую NAND и не предназначена для другого платы/загрузчика:

```text
version
bdinfo
ubi part ubi
ubifsmount ubi0:rootfs
ubifsload 0x02000000 /boot/zImage
ubifsload 0x03000000 /boot/websdr.dtb
setenv bootargs console=ttyPS0,115200 clk_ignore_unused earlycon ubi.mtd=1 root=ubi0:rootfs rootfstype=ubifs rootwait rw
bootz 0x02000000 - 0x03000000
```

Это volatile `setenv`, не `saveenv`. До использования подтвердить, что адреса свободны по текущему `bdinfo`/LMB, что `mtdparts` совпадает с profile и что U-Boot действительно ожидает ту же ECC/BBT схему. `ubi part`/NAND probe на иных сборках может иметь side effects; отчёты Stage2 фиксируют BBT auto-repair в обычной, незаграждённой chain. Если текущая chain неизвестна или эта проверка невозможна — остановиться на read-only UART banner.

Автоматический штатный запуск использует `boot.scr` физического offset `0x009c0000` и U-Boot environment defaults. Для точной цепочки и offsets см. [STAGE10_BOOT_SCRIPT.md](../reports/STAGE10_BOOT_SCRIPT.md); страницу boot script не переписывать в рамках обычного recovery.

## Rootfs и kernel recovery

Если U-Boot/boot chain работает, но текущий boot script не запускается:

- сначала проверить `version`, `bdinfo`, `printenv` без `saveenv`;
- использовать вышеуказанную ручную загрузку только если доступ к UBI и ECC в текущем U-Boot подтверждён;
- если kernel/DT/rootfs внутри UBIFS недоступны, загружать проверенные образы в RAM только после сверки SHA256 и свободных DDR ranges;
- не обновлять NAND «на пробу»: mtd1 писался Linux on-die ECC path, а U-Boot ECC reports не доказывает cross-stage запись;
- после запуска сохранить UART console, `/proc/cmdline`, `mount`, `/proc/mtd`, `dmesg`, SSH identity и rootfs read/write check.

Полный UBI update workflow в ZynqFlash не исполняется. План `zynqflash flash` — dry-run.

## Bootloader/environment/BBT recovery

Наличие UART не даёт доступ к BootROM восстановлению, если FSBL/U-Boot недоступны. Для первого этапа требуется физически испытанный внешний путь (SD Boot strap/image или JTAG) и точный pin/cable/strap map. На дату этих материалов он не сертифицирован.

Environment: U-Boot environment CRC ранее был invalid и использовались compiled defaults. Адреса `0x00e00000`/`0x00e40000` extracted из конкретного U-Boot image; не записывать туда новый env без актуальной бинарной/offset проверки и резервирования.

BBT: legacy/Linux таблицы имеют разные layouts; Linux scan/update ранее менял хвостовые BBT blocks при обычной незаграждённой загрузке. Два raw+OOB backup captures различаются 63 байтами и не являются единым ECC-corrected logical dump. Их SHA256 манифест подтверждает file integrity, но не правильность восстановления. Не пересоздавать BBT на основании одного `bad_blocks=0`, маркеров или этой пары файлов.

FSBL/BOOT.BIN восстановление и replay raw+OOB **не имеют проверенной команды**. Перед будущей записью нужны verified alternate boot path, current per-block map, full corrected backup appropriate to selected ECC path, точный physical/logical skip-bad rule и UART recovery rehearsal. Если любой пункт отсутствует, это не flash-ready состояние.

## Физические резервные копии и их проверка

- Исходные дампы и манифест: `backups/2026-11-04/`; сохранять immutable.
- Script blocks 78–79 prewrite raw+OOB backup: см. `reports/STAGE10_BOOT_SCRIPT.md` и его SHA.
- Важные historical artifacts имеют собственные directory manifests; сначала проверить manifest каждого набора, потом использовать.
- Не смешивать полный raw+OOB dump, main-area on-die read, BOOT.BIN file и UBI image: это разные representation/области.

## Классификация процедур

| Действие | Статус |
|---|---|
| UART console/read-only banner capture | Физически проверено |
| Ручной U-Boot запуск kernel + DTB + UBIFS root из NAND | Физически проверено для исследованной chain |
| Automatic NAND boot и cold boot без SD | Физически проверено на указанном экземпляре |
| Восстановление rootfs после повреждения UBI | Не проверено как recovery/failure test |
| Восстановление FSBL через SD Boot/JTAG | Не проверено |
| Полный corrected raw NAND replay | Не проверено, captures различны |
| Автоматический ZynqFlash recover/flash | Отключено/не реализовано |
