"""FPGA profile catalog, registration and fail-closed profile validation."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
from .registry import validate_resources

CATALOG = Path(__file__).parents[2] / "fpga/profiles/catalog.json"


def catalog():
    return json.loads(CATALOG.read_text())


def register_bitstream(root, profile_id, board_id, bitstream):
    profiles = catalog()["profiles"]
    if profile_id not in profiles:
        raise ValueError(f"unknown FPGA profile: {profile_id}")
    profile = profiles[profile_id]
    if board_id not in profile["boards"]:
        raise ValueError("FPGA profile is not listed for selected board")
    path = Path(bitstream)
    if not path.is_file() or path.is_symlink():
        raise ValueError("bitstream must be a regular local file")
    record = {"schema_version": 1, "profile": profile_id, "board": board_id,
              "path": str(path.resolve()), "size_bytes": path.stat().st_size,
              "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
              "catalog_state": profile["state"], "load_allowed": False,
              "note": "Registration records identity only; it does not qualify or load this bitstream."}
    output = Path(root) / "build/fpga/registered" / (profile_id + ".json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(record, indent=2) + "\n")
    return {**record, "manifest_path": str(output)}


def validate_bitstream(profile_id, board_id, bitstream, manifest):
    profiles = catalog()["profiles"]
    if profile_id not in profiles:
        raise ValueError(f"unknown FPGA profile: {profile_id}")
    profile = profiles[profile_id]
    if board_id not in profile["boards"]:
        raise ValueError("FPGA profile is not compatible with selected board")
    if manifest.get("profile") != profile_id or manifest.get("board") != board_id:
        raise ValueError("FPGA manifest profile/board identity mismatch")
    path = Path(bitstream)
    if not path.is_file() or path.is_symlink():
        raise ValueError("bitstream must be a regular local file")
    measured = hashlib.sha256(path.read_bytes()).hexdigest()
    if measured != manifest.get("sha256"):
        raise ValueError("FPGA bitstream SHA256 does not match manifest")
    if profile.get("state") != "qualified" or not profile.get("manager_load_allowed", False):
        raise ValueError("profile is not qualified for dynamic FPGA Manager loading")
    resources = validate_resources(board_id, profile.get("features", []))
    if resources["conflicts"] or resources["unresolved_routes"]:
        raise ValueError("FPGA profile has unresolved/conflicting board resources")
    return {"profile": profile_id, "sha256": measured, "load_allowed": True}
