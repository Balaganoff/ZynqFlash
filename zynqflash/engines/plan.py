from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import struct
import zlib

from ..manifest import verify_package
from ..profile import BoardProfile, ProfileError


class FlashPlanError(ValueError):
    pass


@dataclass(frozen=True)
class FlashPlan:
    board_profile: str
    engine: str
    component: str
    target: str
    image_size: int
    image_sha256: str
    target_offset: int | None
    target_capacity: int
    eraseblock_bytes: int
    ecc_mode: str
    operations: tuple[str, ...]
    warnings: tuple[str, ...]
    execution_enabled: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


ENGINES = {"uboot-uart", "uboot-tftp", "linux-mtd", "ubi", "sd-image"}


def _validate_ubi_image(image: Path, profile: BoardProfile) -> None:
    geom = profile.nand["geometry"]
    peb = int(geom["eraseblock_bytes"])
    expected = profile.nand["ubi_geometry_observed"]
    if image.stat().st_size % peb:
        raise FlashPlanError("UBI image size is not an integer number of target eraseblocks")
    with image.open("rb") as stream:
        ec = stream.read(64)
    if len(ec) != 64 or ec[:4] != b"UBI#":
        raise FlashPlanError("image does not begin with a valid UBI erase-counter header")
    vid_offset, data_offset = struct.unpack_from(">II", ec, 16)
    crc = zlib.crc32(ec[:60]) ^ 0xFFFFFFFF
    stored_crc = struct.unpack_from(">I", ec, 60)[0]
    if crc != stored_crc:
        raise FlashPlanError("UBI erase-counter header CRC is invalid")
    if vid_offset != int(expected["vid_header_offset"]) or data_offset != int(expected["data_offset"]):
        raise FlashPlanError("UBI image VID/data offsets do not match the selected board profile")
    if int(expected["peb_bytes"]) != peb or int(expected["min_io_bytes"]) != int(geom["page_data_bytes"]):
        raise FlashPlanError("profile UBI geometry conflicts with NAND page/erase geometry")


def make_flash_plan(profile: BoardProfile, package: Path, component: str,
                    engine: str, target: str) -> FlashPlan:
    if engine not in ENGINES:
        raise FlashPlanError(f"unsupported engine {engine!r}; choose from {sorted(ENGINES)}")
    manifest = verify_package(package, profile)
    rows = {r["file"]: r for r in manifest["artifacts"]}
    if component not in rows:
        raise FlashPlanError(f"component {component!r} is not in the verified package")
    row = rows[component]
    image = Path(package) / component
    nand = profile.nand
    if engine == "ubi":
        if target != "mtd1:rootfs":
            raise FlashPlanError("this profile's UBI target must be mtd1:rootfs")
        part = nand["partitions"].get("ubi")
        if not part:
            raise FlashPlanError("profile has no UBI partition")
        capacity = int(part["size_bytes"])
        offset = int(part["offset_bytes"])
        ecc = nand["ecc"]["linux"]
        operations = (f"validate {component} SHA256 and UBI/UBIFS geometry",
                      "verify target currently exposes mtd1 as the intended UBI device",
                      "attach/update the named rootfs volume with the Linux UBI API",
                      "read back volume and verify content hash; mount/read-check before reboot")
        warnings = ("DRY RUN ONLY: execution adapter is disabled in this release",
                    "Never substitute raw nandwrite for UBI volume update",
                    "Existing U-Boot read success does not prove cross-stage ECC write compatibility")
    elif engine == "linux-mtd":
        if target not in nand["partitions"]:
            raise FlashPlanError(f"unknown MTD target {target!r}")
        part = nand["partitions"][target]
        capacity, offset = int(part["size_bytes"]), int(part["offset_bytes"])
        ecc = nand["ecc"]["linux"]
        operations = (f"validate geometry/SHA256 for {target}",
                      "select an explicitly reviewed Linux MTD operation", "read back and hash the written range")
        warnings = ("DRY RUN ONLY: raw MTD writing is disabled in this release",
                    "MTD ECC/on-die behavior is target-specific; this planner will not invent OOB bytes")
    elif engine in {"uboot-uart", "uboot-tftp"}:
        target_map = nand["partitions"].get(target)
        if target != "boot-area" and not target_map:
            raise FlashPlanError("U-Boot target must be an explicit profile partition")
        target_map = target_map or nand["partitions"]["boot-area"]
        capacity, offset = int(target_map["size_bytes"]), int(target_map["offset_bytes"])
        ecc = nand["ecc"]["uboot"]
        operations = ("check UART/U-Boot identity and supported command set",
                      "load image into verified free DDR and hash it in U-Boot",
                      "execute only an explicitly reviewed target-specific operation",
                      "read back using the same supported U-Boot path and verify hash")
        warnings = ("DRY RUN ONLY: no U-Boot command will be sent",
                    "U-Boot ECC differs from Linux profile and is not a universal raw NAND format")
    else:
        sd = profile.data["storage"]["sd"]
        capacity, offset = int(sd["capacity_bytes"]), None
        ecc = "not-applicable"
        operations = ("identify removable device by stable identity, never by guessed /dev/sdX",
                      "validate image partition table and capacity", "write and read back full image")
        warnings = ("DRY RUN ONLY: SD-card writer is disabled in this release",)
    if row["size_bytes"] > capacity:
        raise FlashPlanError(f"image size {row['size_bytes']} exceeds target capacity {capacity}")
    if engine == "ubi":
        _validate_ubi_image(image, profile)
    if engine in {"linux-mtd", "uboot-uart", "uboot-tftp"}:
        erase = int(nand["geometry"]["eraseblock_bytes"])
        if offset is not None and offset % erase:
            raise FlashPlanError("target offset is not eraseblock-aligned")
    else:
        erase = int(nand["geometry"]["eraseblock_bytes"])
    return FlashPlan(profile.board_id, engine, component, target,
                     int(row["size_bytes"]), row["sha256"], offset, capacity,
                     erase, ecc, operations, warnings, execution_enabled=False)


def execute_flash_plan(plan: FlashPlan, *, apply: bool = False) -> None:
    if not apply:
        return
    raise FlashPlanError("write execution is intentionally disabled in this release; only dry-run plans are available")
