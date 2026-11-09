from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class ProfileError(ValueError):
    pass


@dataclass(frozen=True)
class BoardProfile:
    path: Path
    data: dict[str, Any]

    @property
    def board_id(self) -> str:
        return self.data["board"]["id"]

    @property
    def nand(self) -> dict[str, Any]:
        return self.data["storage"]["nand"]

    @classmethod
    def load(cls, path: str | Path, *, operation: str = "general") -> "BoardProfile":
        profile_path = Path(path).resolve()
        try:
            data = json.loads(profile_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ProfileError(f"cannot load profile {profile_path}: {exc}") from exc
        state = data.get("qualification", {}).get("state", "qualified")
        if state != "qualified":
            board_id = data.get("board", {}).get("id", profile_path.stem)
            forbidden = data.get("qualification", {}).get("do_not_use_for", [])
            if operation in forbidden:
                raise ProfileError(
                    f"board profile {board_id} is {state}; operation {operation!r} is "
                    "not qualified for this profile"
                )
            safe_operations = {"detect", "inspect", "backup", "verify", "report"}
            if operation not in safe_operations:
                raise ProfileError(
                    f"board profile {board_id} is {state}; only read-only discovery, "
                    "backup packaging and report operations are allowed"
                )
        profile = cls(profile_path, data)
        profile.validate()
        return profile

    def validate(self) -> None:
        for section, key in (("board", "id"), ("soc", "family"), ("storage", "nand")):
            if section not in self.data:
                raise ProfileError(f"missing profile section: {section}")
            if key not in self.data[section]:
                raise ProfileError(f"missing profile key: {section}.{key}")
        g = self.nand["geometry"]
        required = ("size_bytes", "page_data_bytes", "oob_bytes", "eraseblock_bytes", "eraseblocks")
        missing = [k for k in required if k not in g]
        if missing:
            raise ProfileError(f"missing NAND geometry keys: {', '.join(missing)}")
        if g["page_data_bytes"] * g["pages_per_block"] != g["eraseblock_bytes"]:
            raise ProfileError("NAND page geometry does not match eraseblock size")
        if g["eraseblock_bytes"] * g["eraseblocks"] != g["size_bytes"]:
            raise ProfileError("NAND eraseblock count does not match total size")
        for name, part in self.nand["partitions"].items():
            start, size = part["offset_bytes"], part["size_bytes"]
            if start < 0 or size <= 0 or start + size > g["size_bytes"]:
                raise ProfileError(f"NAND partition {name} is outside the chip")
            if start % g["eraseblock_bytes"] or size % g["eraseblock_bytes"]:
                raise ProfileError(f"NAND partition {name} is not eraseblock-aligned")
        parts = sorted(self.nand["partitions"].items(), key=lambda kv: kv[1]["offset_bytes"])
        for (left_name, left), (right_name, right) in zip(parts, parts[1:]):
            if left["offset_bytes"] + left["size_bytes"] > right["offset_bytes"]:
                raise ProfileError(f"NAND partitions overlap: {left_name}, {right_name}")

        install = self.nand.get("installation")
        if install:
            parts = self.nand["partitions"]
            if install["root_partition"] not in parts:
                raise ProfileError("missing installation root partition")
            chain = install["boot_chain"]
            chain_start, chain_end = chain["offset_bytes"], chain["offset_bytes"] + chain["capacity_bytes"]
            if chain_start < 0 or chain_end > g["size_bytes"]:
                raise ProfileError("boot chain range outside NAND")
            ranges = []
            for name, slot in install["slots"].items():
                if slot["partition"] not in parts:
                    raise ProfileError("slot refers to missing partition: " + name)
                parent = parts[slot["partition"]]
                start, size = slot["offset_bytes"], slot["capacity_bytes"]
                end = start + size
                if size <= 0 or start % g["eraseblock_bytes"] or size % g["eraseblock_bytes"]:
                    raise ProfileError("slot is not eraseblock-aligned: " + name)
                if start < parent["offset_bytes"] or end > parent["offset_bytes"] + parent["size_bytes"]:
                    raise ProfileError("slot outside parent partition: " + name)
                if start < chain_end and end > chain_start:
                    raise ProfileError("slot overlaps preserved boot chain: " + name)
                if slot["partition"] == install["root_partition"]:
                    raise ProfileError("raw slot overlaps UBI-managed root: " + name)
                ranges.append((start, end, name))
            for left, right in zip(sorted(ranges), sorted(ranges)[1:]):
                if left[1] > right[0]:
                    raise ProfileError("installation slots overlap")

    def as_dict(self) -> dict[str, Any]:
        return self.data
