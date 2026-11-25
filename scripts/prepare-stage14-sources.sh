#!/usr/bin/env bash
# Pinned software inputs only. Never connects to hardware or copies board secrets.
set -euo pipefail
cd "$(dirname "$0")/.."
base=$PWD
mkdir -p build/host-tools-src build/toolchains research/sources
br_commit=d5180309b1b66ef3b8eaccca70ad69be8e0729a1
linux_commit=19984dd147fa7fbb7cb14b17400263ad0925c189
if [[ ! -d buildroot/upstream/.git ]]; then git clone https://gitlab.com/buildroot.org/buildroot.git buildroot/upstream; fi
[[ $(git -C buildroot/upstream rev-parse HEAD) == "$br_commit" ]] || git -C buildroot/upstream checkout "$br_commit"
name=armv7-eabihf--glibc--stable-2026.08-1
archive="$base/build/host-tools-src/$name.tar.xz"
expected=9b7e25a74e87dac1e05d399444295e254a3073a056101e3197a859490e5701cd
if [[ ! -f "$archive" ]]; then curl -fL "https://toolchains.bootlin.com/downloads/releases/toolchains/armv7-eabihf/tarballs/$name.tar.xz" -o "$archive"; fi
printf '%s  %s\n' "$expected" "$archive" | sha256sum -c -
[[ -d build/toolchains/$name ]] || tar -xJf "$archive" -C build/toolchains
if [[ ${1:-} == --userspace-only ]]; then
    printf 'Pinned Buildroot and toolchain are ready.\n'
    exit 0
fi
src="$base/research/sources/linux-xlnx-2022.2"
if [[ ! -d "$src/.git" ]]; then git clone --filter=blob:none https://github.com/Xilinx/linux-xlnx.git "$src"; fi
[[ $(git -C "$src" rev-parse HEAD) == "$linux_commit" ]] || git -C "$src" checkout "$linux_commit"
printf 'Pinned Buildroot, toolchain and Linux source available. Use build-stage14-kernel.sh for software cache.\n'
