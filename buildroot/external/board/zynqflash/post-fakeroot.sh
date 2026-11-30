#!/bin/sh
set -eu
for tool in zynqflash-serial-root zynqflash-ssh-key; do
    chmod 0755 "$1/usr/bin/$tool"
done
sed -i 's|^ttyPS0::respawn:.*$|ttyPS0::respawn:/usr/bin/zynqflash-serial-root|' "$1/etc/inittab"
sed -i 's/^root::/root:*:/' "$1/etc/shadow"
if [ -f "$1/root/.ssh/authorized_keys" ]; then
    chown -R 0:0 "$1/root/.ssh"
    chmod 0700 "$1/root/.ssh"
    chmod 0600 "$1/root/.ssh/authorized_keys"
fi
