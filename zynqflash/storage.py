"""Single source of truth for NAND partition and UBI volume sizing."""
from __future__ import annotations

import math
import re
from pathlib import Path

LAYOUT_VERSION = 1


def parse_data_size(value: str | None) -> int | None:
    """Return requested data size in bytes; None means no persistent volume."""
    if value is None:
        return None
    if value.lower() in {"auto", "default"}:
        return -1
    if value.lower() in {"none", "off", "0"}:
        return None
    match = re.fullmatch(r"([1-9][0-9]*)([KMG])?", value.upper())
    if not match:
        raise ValueError("--data-size expects auto, none, or a positive size such as 48M")
    scale = {None: 1, "K": 1024, "M": 1024**2, "G": 1024**3}[match.group(2)]
    return int(match.group(1)) * scale


def make_layout(profile, data_size="auto", rootfs_image_bytes=0):
    """Calculate volume sizes from the profile's measured NAND geometry.

    The on-flash MTD boundaries remain profile-specific.  `/data` is a sibling
    dynamic UBI volume in the rootfs UBI device, so rootfs-only updates can use
    ubiupdatevol without touching it.
    """
    nand = profile.nand
    g = nand["ubi_geometry_observed"]
    peb, leb = int(g["peb_bytes"]), int(g["leb_bytes"])
    parts = nand["partitions"]
    root = parts[nand["installation"]["root_partition"]]
    size = int(root["size_bytes"])
    offset = int(root["offset_bytes"])
    if offset % peb or size % peb:
        raise ValueError("root UBI MTD partition is not eraseblock aligned")
    pebs = size // peb
    bad_reserve = int(nand["installation"].get("ubi_bad_peb_reserve", 40))
    layout_pebs = int(nand["installation"].get("ubi_layout_pebs", 2))
    usable_lebs = pebs - bad_reserve - layout_pebs
    if usable_lebs <= 0:
        raise ValueError("no UBI LEB capacity remains after metadata and bad-block reserve")
    requested = parse_data_size(data_size) if isinstance(data_size, str) or data_size is None else data_size
    root_lebs = max(512, math.ceil(max(1, rootfs_image_bytes) * 1.30 / leb))
    min_free = max(24, math.ceil(usable_lebs * 0.05))
    ubifs_payload_fraction = 0.90
    data_lebs = None
    if requested is not None:
        if requested == -1:
            data_lebs = usable_lebs - root_lebs - min_free
            if data_lebs <= 0:
                raise ValueError("firmware leaves no space for automatic /data")
        else:
            # Reserve 10% inside the UBIFS volume for index/journal metadata,
            # so the requested size approximates user-addressable file space.
            data_lebs = math.ceil(requested / (leb * ubifs_payload_fraction))
        if root_lebs + data_lebs + min_free > usable_lebs:
            maximum = int(max(0, usable_lebs - root_lebs - min_free) * leb * ubifs_payload_fraction)
            raise ValueError(f"requested /data does not fit; maximum with current firmware and reserve is {maximum // 1048576}M")
    if root_lebs + (data_lebs or 0) > usable_lebs:
        raise ValueError("rootfs and /data exceed UBI volume capacity")
    return {
        "version": LAYOUT_VERSION,
        "board_profile": profile.board_id,
        "nand_partition": nand["installation"]["root_partition"],
        "mtd_offset_bytes": offset,
        "mtd_size_bytes": size,
        "peb_bytes": peb,
        "leb_bytes": leb,
        "partition_pebs": pebs,
        "bad_block_reserve_pebs": bad_reserve,
        "bad_block_reserve_evidence": nand["installation"].get("ubi_bad_peb_reserve_evidence", "profile default; verify on target before writing"),
        "ubi_layout_pebs": layout_pebs,
        "usable_volume_lebs": usable_lebs,
        "rootfs_image_bytes": int(rootfs_image_bytes),
        "requested_mode": "none" if requested is None else ("auto" if requested == -1 else str(data_size)),
        "rootfs_volume_lebs": root_lebs if data_lebs is not None else usable_lebs,
        "rootfs_volume_bytes": (root_lebs if data_lebs is not None else usable_lebs) * leb,
        "data_volume": None if data_lebs is None else {
            "name": "data", "filesystem": "ubifs", "mountpoint": "/data",
            "requested_bytes": None if requested == -1 else requested,
            "volume_lebs": data_lebs, "volume_bytes": data_lebs * leb,
            "estimated_user_bytes": int(data_lebs * leb * ubifs_payload_fraction),
            "user_capacity_estimate_fraction": ubifs_payload_fraction,
        },
        "unallocated_lebs": usable_lebs - root_lebs - (data_lebs or 0) if data_lebs is not None else 0,
        "rootfs_update_headroom_percent": 30,
        "mtd_partition_layout_sha256_source": "board-profile nand.partitions",
        "alignment_verified": True,
    }


def validate_live_mtd(profile, inventory):
    """Accept only the current profile map or an explicitly declared migration map."""
    from .hardware.detect import qualify
    qualify(profile, inventory)
    return inventory.get("partition_layout", "current")


def validate_dtb_partitions(profile, dtb):
    """Check the qualified DTB's fixed-partitions nodes against the profile map."""
    import subprocess
    result=subprocess.run(['dtc','-I','dtb','-O','dts',str(dtb)],capture_output=True,text=True)
    if result.returncode:
        raise ValueError('cannot decode qualified DTB for NAND layout verification')
    source=result.stdout
    labels={}
    pos=source.find('partitions {')
    if pos<0:raise ValueError('qualified DTB has no fixed-partitions node')
    block=source[pos:]
    for match in re.finditer(r'partition@[0-9a-fA-F]+\s*\{(.*?)(?=\n\s*partition@|\n\s*};)',block,re.S):
        body=match.group(1)
        label=re.search(r'label\s*=\s*"([^"]+)"',body)
        reg=re.search(r'reg\s*=\s*<([^>]+)>',body)
        if not label or not reg:continue
        cells=[int(x,16) for x in re.findall(r'0x([0-9a-fA-F]+)',reg.group(1))]
        if len(cells)>=2:labels[label.group(1)]=(cells[-2],cells[-1])
    expected=profile.nand['partitions']
    for name,part in expected.items():
        if name not in labels:
            # V1.2's factory tail is deliberately outside its MTD table.
            if name=='reserved-tail' and profile.board_id.endswith('v1.2'):continue
            raise ValueError('DTB omits profile NAND partition '+name)
        actual=labels[name]
        if actual!=(int(part['offset_bytes']),int(part['size_bytes'])):
            raise ValueError('DTB NAND partition differs from profile: '+name)
    required=set(expected)
    if profile.board_id.endswith('v1.2'):required.discard('reserved-tail')
    if set(labels)!=required:
        raise ValueError('DTB contains missing or obsolete NAND partitions')
    return labels


def apply_profile_partitions(profile, dtb, *, rename=None, remove=()):
    """Write NAND `reg` properties into the cached DTB from the board profile."""
    import subprocess
    dtb=Path(dtb)
    result=subprocess.run(['dtc','-I','dtb','-O','dts',str(dtb)],capture_output=True,text=True)
    if result.returncode:raise ValueError('cannot decode qualified DTB before applying NAND map')
    stack=[];paths={}
    node_re=re.compile(r'(?:(?:[A-Za-z0-9_]+):\s*)?([A-Za-z0-9,._+@-]+)\s*\{\s*$')
    for line in result.stdout.splitlines():
        stripped=line.strip()
        if stripped.startswith('};'):
            if stack:stack.pop()
            continue
        match=node_re.match(stripped)
        if match:stack.append(match.group(1));continue
        label=re.search(r'label\s*=\s*"([^"]+)"',stripped)
        if label and stack:paths[label.group(1)]='/'+ '/'.join(stack)
    current=profile.nand['partitions']
    for old, new in (rename or {}).items():
        if old not in paths or new in paths or new not in current:
            raise ValueError(f'Cannot rename DTB NAND partition {old} to {new}')
        path=paths.pop(old)
        subprocess.run(['fdtput','-t','s',str(dtb),path,'label',new],check=True)
        paths[new]=path
    for name in remove:
        if name not in paths or name in current:
            raise ValueError(f'Cannot remove DTB NAND partition {name}')
        subprocess.run(['fdtput','-r',str(dtb),paths.pop(name)],check=True)
    legacy_names=set().union(*(set(parts) for parts in profile.nand.get('legacy_partitions',{}).values())) if profile.nand.get('legacy_partitions') else set()
    for name in list(paths):
        if name in current:continue
        if name in legacy_names:subprocess.run(['fdtput','-r',str(dtb),paths[name]],check=True)
    for name,part in current.items():
        if name=='reserved-tail' and profile.board_id.endswith('v1.2'):continue
        path=paths.get(name)
        if not path:raise ValueError('cannot locate DTB node for profile partition '+name)
        subprocess.run(['fdtput','-t','x',str(dtb),path,'reg',
                        hex(int(part['offset_bytes'])),hex(int(part['size_bytes']))],check=True)
    validate_dtb_partitions(profile,dtb)
    return dtb
