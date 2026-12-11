# Временная настройка постоянного MAC / Persistent MAC workaround

## Статус на 11 декабря 2026 года

**Опубликованный установочный образ 1.0.1 ещё не пересобран с автоматическим назначением уникального MAC.** Этот документ описывает ручное временное решение для уже установленной NAND-системы.

В испытанной NAND-системе V1.3 команда `cat /sys/class/net/eth0/address` показала общий адрес `00:0a:35:00:01:22`. После применения скрипта новый MAC подтвердился в sysfs, Ethernet поднялся и DHCP выдал новый IPv4. Перезагрузка всей платы и холодное включение после этой правки пока не проверены.

Для каждой платы выбирайте отдельный адрес. Нельзя копировать один пример на несколько устройств в одной сети. Используйте локально администрируемый unicast MAC с началом `02:`. Индивидуальный адрес испытанной платы здесь не публикуется.

## Установка через UART

Откройте root-консоль уже установленной системы, загруженной из NAND. Нужны существующие `/etc/init.d/S40network`, постоянный раздел `/data` и команда `ip`. Выполняйте изменение через UART: перезапуск Ethernet прервёт SSH, а DHCP может выдать другой IP.

### 1. Выберите адрес именно для этой платы

В примере ниже обязательно замените адрес своим. При ручном распределении удобно вести список адресов плат и менять последние байты.

```sh
task_new_mac='02:12:34:56:78:9a'
mkdir -p /data/config/zynqflash
if [ ! -e /data/config/zynqflash/mac-address.before ]; then
    cat /sys/class/net/eth0/address > /data/config/zynqflash/mac-address.before
fi
printf '%s\n' "$task_new_mac" > /data/config/zynqflash/mac-address
```

`mac-address.before` сохраняет адрес до первого применения этого решения. Это не обязательно заводской адрес: загрузчик уже мог подставить общий адрес по умолчанию.

### 2. Создайте скрипт запуска

```sh
cat > /etc/init.d/S39mac-address <<'EOF'
#!/bin/sh
case "$1" in
    start|restart)
        task_mac=$(cat /data/config/zynqflash/mac-address) || exit 1
        ip link set dev eth0 down || exit 1
        ip link set dev eth0 address "$task_mac" || exit 1
        ;;
    stop)
        ;;
esac
EOF
chmod 755 /etc/init.d/S39mac-address
sync
```

На испытанной системе скрипты выполняются по имени. `S39mac-address` расположен перед `S39network-config` и `S40network`: адрес назначается до запроса DHCP.

Скрипт читает выбранный MAC из файла, опускает интерфейс и задаёт ему адрес. Сам интерфейс затем поднимает штатный `S40network`. Нового случайного адреса при каждой загрузке не создаётся.

### 3. Примените и проверьте

```sh
/etc/init.d/S40network stop
/etc/init.d/S39mac-address start && /etc/init.d/S40network start
cat /sys/class/net/eth0/address
ip -4 addr show dev eth0
ip route
```

Если DHCP написал `no lease, forking to background`, он продолжает запрос в фоне. Повторите `ip -4 addr show dev eth0` позже либо посмотрите выдачу DHCP на роутере. По новому адресу открывайте WebSDR на порту 8073.

MAC и скрипт записаны в NAND и предназначены для применения при следующих загрузках. Отдельно проверьте сохранение адреса после следующей запланированной перезагрузки. В исходном испытании в этой заметке подтверждена только работа без перезагрузки всей платы.

## Возврат адреса до изменения

Через UART:

```sh
cp /data/config/zynqflash/mac-address.before /data/config/zynqflash/mac-address
sync
/etc/init.d/S40network stop
/etc/init.d/S39mac-address start && /etc/init.d/S40network start
cat /sys/class/net/eth0/address
ip -4 addr show dev eth0
```

## Что войдёт в исправление инсталлера

Автоматическое назначение и сохранение индивидуального MAC ещё предстоит реализовать и включить в новый образ. Нужны однократное создание адреса при отсутствии пригодного индивидуального, сохранение существующего выбора, применение до запуска сети и сохранность при обновлениях.

Ручной скрипт находится в rootfs, а адрес — в `/data`. Замена rootfs при переустановке может удалить скрипт даже при сохранении файла адреса. Одного сохранения `/data` для такой переустановки недостаточно: поддержку применения MAC нужно включить в новый rootfs.

Установщик сохраняет загрузчик и его окружение. В штатном U-Boot Bitmain [подготовка FDT](https://github.com/bitmaintech/u-boot-soc/blob/fb1d3e703dff5f53b529a05ed227752be0d42e3a/common/image-fdt.c#L468) вызывает перенос `ethaddr` в Device Tree. В [настройках по умолчанию](https://github.com/bitmaintech/u-boot-soc/blob/fb1d3e703dff5f53b529a05ed227752be0d42e3a/include/configs/zynq-common.h#L184) есть общий адрес, поэтому само сохранение загрузчика не гарантирует уникальность MAC всех установленных плат.

## English

**As of 2026-12-11, the published installer 1.0.1 image has not been rebuilt with automatic unique MAC provisioning.** The commands above are a manual workaround for an already installed NAND system.

Choose a different locally administered unicast MAC beginning with `02:` for every board. Replace the example value before running the commands. Use the root UART console because restarting Ethernet disconnects SSH; DHCP may assign a different IP.

1. The first command block stores the chosen address in `/data/config/zynqflash/mac-address` and keeps the previous address in `mac-address.before`.
2. The second block installs the exact startup script as `/etc/init.d/S39mac-address` and makes it executable. On the tested system it runs before the existing network configuration and startup scripts.
3. The third block stops the network, applies the MAC and restarts the network. Read sysfs and the IPv4 state to verify the result. A background DHCP client can take time to acquire a lease.
4. The rollback block restores the address recorded before this workaround.

The chosen MAC and startup script are stored in NAND. Runtime MAC replacement and acquisition of a new DHCP IPv4 were verified on one V1.3 board. Whole-board reboot and cold-boot persistence have not yet been tested after this change; verify them at the next planned reboot.

The installer still needs permanent per-board MAC provisioning, preservation across updates and early application before networking. The startup script lives in rootfs, so replacing rootfs can remove it even when the address file in `/data` survives. Do not treat this documentation update as a rebuilt installer image.
