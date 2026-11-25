#!/bin/sh
set -eu
if [ "$#" -ne 2 ]; then
	echo "Usage: $0 KERNEL_BUILD_OUTPUT DESTINATION" >&2
	exit 2
fi
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
kernel_out=$1
dest=$2
kernel_src=$root/research/sources/linux-xlnx-2022.2
cross=$root/build/toolchains/armv7-eabihf--glibc--stable-2026.08-1/bin/arm-buildroot-linux-gnueabihf-
[ -f "$kernel_out/.config" ] || { echo "missing configured kernel build tree: $kernel_out" >&2; exit 1; }
[ -x "${cross}gcc" ] || { echo "missing ARM cross compiler: ${cross}gcc" >&2; exit 1; }
mkdir -p "$dest"
make -C "$kernel_src" O="$(CDPATH= cd -- "$kernel_out" && pwd)" ARCH=arm CROSS_COMPILE="$cross" \
	M="$root/buildroot/external/package/sdrdma-safe/src" modules
cp "$root/buildroot/external/package/sdrdma-safe/src/sdrdma_safe.ko" "$dest/sdrdma_safe.ko"
release_file=$kernel_out/include/config/kernel.release
[ -r "$release_file" ] || { echo "missing generated kernel release: $release_file" >&2; exit 1; }
cat "$release_file" >"$dest/kernelrelease"
