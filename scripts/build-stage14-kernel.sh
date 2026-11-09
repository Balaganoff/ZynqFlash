#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
base=$PWD
src="$base/research/sources/linux-xlnx-2022.2"
out="$base/build/stage14/kernel"
cache="$base/build/stage13/partitioned-kernel"
driver=drivers/mtd/nand/raw/pl35x-nand-controller.c
[[ $(git -C "$src" rev-parse HEAD) == 19984dd147fa7fbb7cb14b17400263ad0925c189 ]]
[[ -z $(git -C "$src" status --porcelain) ]] || { echo 'Kernel source must be clean' >&2; exit 2; }
mkdir -p "$out" "$cache"
cp buildroot/external/board/zynqflash/kernel.config "$out/.config"
cleanup() { git -C "$src" restore -- "$driver"; }
trap cleanup EXIT
patch -d "$src" -p1 < buildroot/external/board/zynqflash/pl35x-no-bbt.patch
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-1788535917}
export KBUILD_BUILD_TIMESTAMP="$(date -u -d "@$SOURCE_DATE_EPOCH" '+%Y-%m-%d %H:%M:%S UTC')"
export KBUILD_BUILD_USER=zynqflash KBUILD_BUILD_HOST=builder
cross="$base/build/toolchains/armv7-eabihf--glibc--stable-2026.08-1/bin/arm-buildroot-linux-gnueabihf-"
make -C "$src" O="$out" ARCH=arm CROSS_COMPILE="$cross" olddefconfig
make -C "$src" O="$out" ARCH=arm CROSS_COMPILE="$cross" -j"${JOBS:-8}" zImage modules
cp "$out/arch/arm/boot/zImage" "$cache/zImage"
make -C "$src" O="$out" ARCH=arm CROSS_COMPILE="$cross" INSTALL_MOD_PATH="$cache/modules" modules_install
for revision in 1.2 1.3; do
    if [[ "$revision" == 1.2 ]]; then dest=build/stage9/fit/system.dtb; else dest=build/stage13/nand-install/nand-system.dtb; fi
    mkdir -p "$(dirname "$dest")"
    dtc -q -I dts -O dtb -o "$dest" "buildroot/external/board/zynqflash/v$revision/system.dts"
done
printf 'Software cache prepared. Existing qualified BootGen images must be supplied locally; they are never downloaded from this repository.\n'
