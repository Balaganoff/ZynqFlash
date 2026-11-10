"""Stage 16 hardware feature catalog and fail-closed resource validation."""
from __future__ import annotations
import json
from pathlib import Path

_DATA = Path(__file__).parents[1] / "data" / "platform"


def _read(name):
    return json.loads((_DATA / name).read_text())


def features():
    return _read("features.json")["features"]


def boards():
    return _read("boards.json")["boards"]


def resolve_features(selected):
    catalog = features()
    requested = [item.strip() for item in selected if item.strip()]
    unknown = sorted(set(requested) - catalog.keys())
    if unknown:
        raise ValueError("unknown platform feature(s): " + ", ".join(unknown))
    resolved = set()
    def add(name):
        if name in resolved:
            return
        for dependency in catalog[name]["requires"]:
            add(dependency)
        resolved.add(name)
    for name in requested:
        add(name)
    return sorted(resolved)


def validate_resources(board_id, selected):
    """Return a machine-readable report; unknown/unmeasured pins never pass as safe."""
    profile = boards().get(board_id)
    if profile is None:
        raise ValueError(f"unknown platform board: {board_id}")
    catalog = features()
    enabled = resolve_features(selected)
    conflicts, unresolved, claims = [], [], {}
    for name in enabled:
        for resource in catalog[name]["uses"]:
            claims.setdefault(resource, []).append(name)
            mapping = profile["resources"].get(resource)
            if mapping is None:
                unresolved.append({"feature": name, "resource": resource, "reason": "no board resource record"})
            elif mapping["state"] == "reserved":
                conflicts.append({"feature": name, "resource": resource, "owner": mapping.get("owner"), "evidence": mapping.get("evidence")})
            elif mapping["state"] == "unknown":
                unresolved.append({"feature": name, "resource": resource, "reason": mapping.get("evidence")})
    collisions = {resource: names for resource, names in claims.items() if len(names) > 1}
    for resource, names in collisions.items():
        # Multiple protocols may share a bus, but pin assignment still requires board qualification.
        if resource not in {"i2c-bus", "spi-bus", "gpio", "gpio-inputs"}:
            conflicts.append({"resource": resource, "features": names, "owner": "multiple selected modules"})
    return {
        "board": board_id,
        "electrical_map": profile["electrical_map"],
        "features": enabled,
        "resource_claims": claims,
        "conflicts": conflicts,
        "unresolved_routes": unresolved,
        "safe_for_pinmux_generation": not conflicts and not unresolved,
        "physical_validation": "not asserted by configuration planning"
    }


def describe():
    return [{"id": name, **definition} for name, definition in sorted(features().items())]
