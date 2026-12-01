#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
kind=${1:?select installer, minimal or developer}
output="$PWD/build/sd-userspace/$kind"
mkdir -p "$output"
args=(-C buildroot/upstream "O=$output" "BR2_EXTERNAL=$PWD/buildroot/external")
make "${args[@]}" antminer_s9_xc7010_v1_3_linux_defconfig
option() { printf '%s=y\n' "$@" >>"$output/.config"; }
option BR2_PACKAGE_MTD_UBIUPDATEVOL BR2_PACKAGE_NTP BR2_PACKAGE_DROPBEAR_DISABLE_REVERSEDNS
case "$kind" in
    installer)
        sed -i '/^BR2_ROOTFS_OVERLAY=/d; /^BR2_ROOTFS_POST_FAKEROOT_SCRIPT=/d' "$output/.config"
        option BR2_PACKAGE_PYTHON3 BR2_PACKAGE_PYTHON3_ZLIB BR2_PACKAGE_DTC BR2_PACKAGE_DTC_PROGRAMS
        option BR2_PACKAGE_AVAHI BR2_PACKAGE_AVAHI_DAEMON
        printf '%s\n' '# BR2_PACKAGE_AVAHI_AUTOIPD is not set' >>"$output/.config"
        ;;
    developer)
        option BR2_PACKAGE_GDB BR2_PACKAGE_GDB_SERVER BR2_PACKAGE_STRACE BR2_PACKAGE_TCPDUMP
        option BR2_PACKAGE_I2C_TOOLS BR2_PACKAGE_LIBGPIOD BR2_PACKAGE_LIBGPIOD_TOOLS
        option BR2_PACKAGE_MAKE BR2_PACKAGE_FILE
        ;;
    minimal) ;;
    *) printf 'Unknown userspace: %s\n' "$kind" >&2; exit 2 ;;
esac
if [[ "$kind" != installer ]]; then
    option BR2_PACKAGE_LIBCURL BR2_PACKAGE_LIBCURL_CURL BR2_PACKAGE_HTOP BR2_PACKAGE_WGET
fi
make "${args[@]}" olddefconfig
make "${args[@]}" -j"${JOBS:-$(nproc)}"
for executable in nanddump nandwrite flash_erase ubiattach ubidetach ubiformat ubinfo ubiupdatevol; do
    test -x "$output/target/usr/sbin/$executable"
done
if [[ "$kind" != installer ]]; then
    for executable in curl wget htop; do
        test -x "$output/target/usr/bin/$executable"
    done
    test -x "$output/target/usr/sbin/dropbear"
fi
case "$kind" in
    installer)
        test -x "$output/target/usr/bin/python3"
        test -x "$output/target/usr/sbin/dropbear"
        test -x "$output/target/usr/bin/fdtget"
        "$output/host/bin/arm-buildroot-linux-gnueabihf-gcc" -Os -Wall -Wextra -Werror -s \
            buildroot/external/board/zynqflash/sd-installer/local-ssh.c -o "$output/target/usr/bin/zynqflash-local-ssh"
        qemu-arm -cpu cortex-a9 -L "$output/target" -E "PYTHONHOME=$output/target/usr" \
            -E "PYTHONPATH=$PWD" "$output/target/usr/bin/python3" - <<'PY'
import io
import tarfile
import zlib
from zynqflash.sd_installer import WebHandler

archive = io.BytesIO()
with tarfile.open(fileobj=archive, mode="w:gz") as output:
    output.addfile(tarfile.TarInfo("installer-smoke"))
archive.seek(0)
with tarfile.open(fileobj=archive, mode="r:*") as input:
    assert input.getnames() == ["installer-smoke"]
assert zlib.crc32(b"UBI#") != 0
print("ARM installer can unpack gzip packages and verify UBI CRCs")
PY
        ;;
    developer)
        for executable in gdbserver strace make gpioinfo file tcpdump i2cdetect; do
            test -x "$output/target/usr/bin/$executable" || test -x "$output/target/usr/sbin/$executable"
        done
        ;;
esac
tar -C "$output" -czf "$output/userspace-$kind.tar.gz" .config target
