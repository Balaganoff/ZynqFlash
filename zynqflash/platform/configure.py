"""Buildroot configuration and hardware-plan generator for Stage 16."""
from __future__ import annotations
import json
from pathlib import Path
from .registry import boards, features, resolve_features, validate_resources


def _tokens(value):
    if not value:
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return list(value)


def _set_symbol(config, symbol, value):
    lines = config.read_text().splitlines()
    lines = [line for line in lines if not (line.startswith(symbol + "=") or line == f"# {symbol} is not set")]
    rendered = value if value in {"y", "n"} else '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'
    lines.append(f"{symbol}={rendered}")
    config.write_text("\n".join(lines) + "\n")


def _append_overlay(config, overlay):
    lines = config.read_text().splitlines()
    current, kept = [], []
    for line in lines:
        if line.startswith("BR2_ROOTFS_OVERLAY="):
            raw = line.split("=", 1)[1].strip().strip('"')
            current.extend(raw.split())
        elif line != "# BR2_ROOTFS_OVERLAY is not set":
            kept.append(line)
    value = str(overlay.resolve())
    if value not in current:
        current.append(value)
    kept.append('BR2_ROOTFS_OVERLAY="' + " ".join(current) + '"')
    config.write_text("\n".join(kept) + "\n")


def configure(root, board_id, variant, selected, output):
    from ..cli import profile
    if variant not in {"linux", "sdr"}:
        raise ValueError("variant must be linux or sdr")
    selected = resolve_features(["linux-core", *_tokens(selected)])
    board_profile = profile(board_id)
    catalog = features()
    resource_report = validate_resources(board_id, selected)
    if resource_report["conflicts"]:
        details = "; ".join(
            f"{item['feature']} claims {item['resource']} owned by {item.get('owner', 'another module')}"
            for item in resource_report["conflicts"]
        )
        raise ValueError("hardware resource conflict: " + details)

    base = Path(root) / "buildroot/external/configs" / board_profile.data["builder"]["defconfig"].format(variant=variant)
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    config = out / "buildroot.config"
    config.write_text(base.read_text())

    # Only board-profile entries explicitly marked available can grant access.
    profile_data = boards()[board_id]
    allowlist = {key: value for key, value in profile_data["resources"].items() if value.get("state") == "available"}
    policy = {"board": board_id, "schema_version": 1, "gpio": {}, "i2c": {}, "spi": {}, "uart": {},
              "qualified_resources": allowlist, "default_physical_io": "disabled"}
    service = {"schema_version": 1, "board": board_id, "variant": variant, "features": selected,
               "physical_io": "disabled unless a board profile explicitly enables a measured route",
               "tx_enabled": False, "default_profile": "SOFTWARE TEST SOURCE" if variant == "sdr" else "linux"}
    overlay = out / "rootfs-overlay"
    etc = overlay / "etc/zynqplatform"
    etc.mkdir(parents=True, exist_ok=True)
    (etc / "platform.json").write_text(json.dumps(service, indent=2) + "\n")
    (etc / "hardware-policy.json").write_text(json.dumps(policy, indent=2) + "\n")
    _append_overlay(config, overlay)

    symbols = sorted({symbol for name in selected for symbol in catalog[name]["buildroot_symbols"]})
    for symbol in symbols:
        _set_symbol(config, symbol, "y")

    # Never enable a pinmux route that the board profile has not qualified.
    fragment = out / "system.dts.fragment"
    fragment.write_text(
        "/* Stage 16 generated fragment. No pinmux/controller changes are emitted\n"
        " * because external MIO routes are not yet qualified for this board.\n"
        " * Keep i2c0/i2c1 disabled until measured board-specific pinctrl is added.\n"
        " */\n"
    )
    manifest = {
        "schema_version": 1,
        "board": board_id,
        "variant": variant,
        "features": selected,
        "buildroot_config": config.name,
        "rootfs_overlay": str(overlay),
        "device_tree_fragment": fragment.name,
        "resource_validation": resource_report,
        "service_config": service,
        "hardware_policy": policy,
        "status": "configuration-generated; no unqualified pinmux is enabled",
    }
    (out / "platform.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest
