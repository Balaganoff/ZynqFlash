# Buildroot workspace

Исходники: официальный Buildroot 2026.08, commit
`d5180309b1b66ef3b8eaccca70ad69be8e0729a1`, каталог `upstream/`.
External tree: `external/`, BR2_EXTERNAL_WEBSDR.

Две отдельные конфигурации:

- `websdr_base_defconfig`: исходный путь с собственной сборкой GCC/glibc,
  headers 5.15. Промежуточные результаты в `build/stage2/output/`;
  сборка GCC остановлена, готовым SDK этот каталог не является.
- `websdr_ram_defconfig`: минимальный RAM userspace этапа 2 с проверенным SDK
  Bootlin 2026.08-1, GCC 15.3, glibc 2.44, headers 5.10.
  Результат в `build/stage2/ram-output/`. C++/OpenMP capability указаны согласно SDK;
  базовые приложения их не требуют. Сетевые утилиты и modprobe берутся из BusyBox.

```sh
scripts/build-stage2.sh
python3 tools/check_stage2_toolchain.py
scripts/check-stage2-build.sh
```

Скрипты работают локально. Проверочный запуск происходит в QEMU, а не на плате.
Архив Bootlin закреплён официальным SHA256; скрипт проверяет его перед использованием.
Встроенная SDK `README.txt` содержит инструкции пересборки самого toolchain.
Битовая воспроизводимость двух полных независимых SDK-сборок здесь не заявляется.
Фактические результаты тестов и размеры: `reports/BUILDROOT_STAGE2.md`.

Cortex-A9 требует явных BR2_ARM_ENABLE_NEON/VFP и EABIHF: одного названия CPU
недостаточно для корректного выбора hard-float. glibc SDK использует headers 5.10,
которые не новее тестируемого kernel 5.15.36.

Тестовый FIT использует сохранённое ядро платы, а не заново собранное ядро.
Его DT локально изменён: NAND выключена, SDR reserved-memory сохранена.
Новый FSBL/U-Boot не включены: риск ранней записи BBT остаётся отдельным gate.
Конфигурация не является разрешением загрузить FIT на плате.

Overlay содержит публичный ключ текущего оператора, DHCP eth0 и key-only Dropbear.
Приватных SSH-ключей в rootfs нет. Host keys в RAM-тесте создаются заново;
постоянное хранилище идентичности нужно спроектировать до production.
Тяжёлые SDR-приложения, Python, профили и ядровые модули пока не перенесены.
JSON manifests профилей остаются drafts и автоматически не активируются.

Source baseline закреплён для исследования. Перед production выбрать
поддерживаемый maintenance/LTS release и проверить изменения.
Не подменять board DT/FSBL конфигурацией ZedBoard/MicroZed.
