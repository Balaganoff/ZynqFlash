#!/usr/bin/env bash
set -euo pipefail
artifacts=$(realpath "${1:?CI artifact directory required}")
inputs=$(realpath "${2:?board input directory required}")
out=$(realpath -m "${3:?output directory required}")
revision=${4:-V1.3}
case "$revision" in
    V1.2|V1.3) board="antminer-s9-xc7010-${revision,,}" ;;
    universal|universal-bench) board="universal-bench" ;;
    *) printf 'Unsupported board revision: %s\n' "$revision" >&2; exit 2 ;;
esac
mkdir -p "$out"
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-1788535917}
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
for kind in installer minimal developer; do
    mkdir "$scratch/$kind"
    tar -xf "$artifacts/sd-userspace-$kind/userspace-$kind.tar.gz" -C "$scratch/$kind"
done
kernel="$artifacts/sd-kernel/partitioned-kernel/zImage"
dtb="$artifacts/sd-kernel/nand-install/nand-system.dtb"
python3 -m zynqflash.sd_image "$scratch/installer" "$scratch/minimal" "$scratch/developer" \
    "$kernel" "$dtb" "$inputs" "$scratch/stage" --board "$board"

truncate -s 256M "$scratch/fat.img"
mkfs.vfat -F 32 -i 5a463130 -n ZYNQFLASH "$scratch/fat.img"
for file in "$scratch/stage/boot/"*; do
    touch -d "@$SOURCE_DATE_EPOCH" "$file"
    mcopy -m -i "$scratch/fat.img" "$file" ::
done
mdir -i "$scratch/fat.img" ::
truncate -s 1792M "$scratch/data.img"
E2FSPROGS_FAKE_TIME="$SOURCE_DATE_EPOCH" mke2fs -q -t ext4 -F -L ZFINSTALLER \
    -U 5a463130-0000-4000-8000-000000000002 \
    -O none,has_journal,extent,filetype,dir_index,metadata_csum,extra_isize \
    -E 'lazy_itable_init=0,lazy_journal_init=0,hash_seed=5a463130-0000-4000-8000-000000000002' \
    -d "$scratch/stage/data" "$scratch/data.img"
e2fsck -fn "$scratch/data.img"
image="$scratch/ZynqFlash-Installer-1.0-$revision.img"
truncate -s "$((2049 * 1024 * 1024))" "$image"
printf 'label: dos\nlabel-id: 0x5a463130\nstart=2048,size=524288,type=c,bootable\nstart=526336,size=3670016,type=83\n' | sfdisk "$image"
dd if="$scratch/fat.img" of="$image" bs=1M seek=1 conv=notrunc,sparse status=none
dd if="$scratch/data.img" of="$image" bs=1M seek=257 conv=notrunc,sparse status=none
sfdisk --verify "$image"
artifact=$(basename "$image").gz
gzip -n -1 -c "$image" >"$out/$artifact"
gzip -t "$out/$artifact"
(cd "$out"; sha256sum "$artifact" >SHA256SUMS)
