#!/bin/sh
# Re-exec BusyBox PID 1 on a private RAM filesystem before NAND maintenance.
set -eu
[ "$(id -u)" = 0 ]
[ ! -e /etc/zynqflash-ram ]
grep -q 'ubi.* / ubifs ' /proc/mounts
[ -x /sbin/pivot_root ] || command -v pivot_root >/dev/null
ram=/mnt/zynqflash-ram
mkdir -p "$ram"
mount -t tmpfs -o size=192m,mode=0755 zynqflash-ram "$ram"
for d in bin sbin lib usr etc opt srv root var data; do
    [ ! -e "/$d" ] || cp -a "/$d" "$ram/"
done
mkdir -p "$ram/dev" "$ram/proc" "$ram/sys" "$ram/run" "$ram/tmp" "$ram/mnt" "$ram/oldroot"
chmod 1777 "$ram/tmp"
rm -f "$ram/etc/init.d/S97leds" "$ram/etc/init.d/S98websdr"
echo 'ZynqFlash RAM maintenance' > "$ram/etc/issue"
echo ram > "$ram/etc/zynqflash-ram"
cat > "$ram/etc/inittab" <<'INIT'
::sysinit:/etc/init.d/rcS
ttyPS0::respawn:/sbin/getty -L ttyPS0 115200 vt100
::restart:/sbin/init
::shutdown:/bin/sync
INIT
cat > "$ram/etc/init.d/S00zynqflash" <<'DETACH'
#!/bin/sh
[ "$1" = start ] || exit 0
# PID 1 has re-execed from RAM; all processes from NAND have been stopped.
set -eu
mount -t proc proc /proc 2>/dev/null || true
while grep -q ' /oldroot/' /proc/mounts; do
    p=$(awk '$2 ~ /^\/oldroot\// { print $2 }' /proc/mounts | sort -r | head -n1)
    [ -n "$p" ] || break
    umount "$p" || exit 1
done
if umount /oldroot; then
    for u in /sys/class/ubi/ubi[0-9]; do
        [ -e "$u/mtd_num" ] || continue
        n=${u##*ubi}
        ubidetach /dev/ubi_ctrl -d "$n" || exit 1
    done
    echo ZYNQFLASH_RAM_READY > /run/zynqflash-state
    echo ZYNQFLASH_RAM_READY > /dev/console
else
    echo ZYNQFLASH_RAM_OLDROOT_BUSY > /run/zynqflash-state
    echo ZYNQFLASH_RAM_OLDROOT_BUSY > /dev/console
fi
DETACH
chmod 755 "$ram/etc/init.d/S00zynqflash"
sync
for d in dev proc sys run tmp; do mount -o move "/$d" "$ram/$d"; done
cd "$ram"
pivot_root . oldroot
cd /
# exec releases this shell's old NAND executable/library references.
exec /bin/sh -c 'kill -HUP 1; sleep 1; kill -QUIT 1'
