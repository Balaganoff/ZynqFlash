from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .engines.plan import ENGINES, FlashPlanError, execute_flash_plan, make_flash_plan
from .manifest import ManifestError, create_package, sha256_file, verify_backup, verify_package
from .profile import BoardProfile, ProfileError
from .hardware.uart import UartConsole, UartError

ROOT = Path(__file__).resolve().parents[1]
REPO_PROFILE = ROOT / "profiles/antminer-s9-xc7010-v1.2.json"
DEFAULT_PROFILE = REPO_PROFILE if REPO_PROFILE.is_file() else Path(__file__).parent / "data/antminer-s9-xc7010-v1.2.json"


class CommandError(RuntimeError):
    pass


def load_profile(path: str | None, *, operation: str = "general") -> BoardProfile:
    return BoardProfile.load(path or DEFAULT_PROFILE, operation=operation)


def ssh_readonly(host: str, script: str, known_hosts: str | None = None) -> str:
    cmd = ["ssh", "-F", "/dev/null", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
           "-o", "UpdateHostKeys=no", "-o", "ConnectTimeout=8"]
    if known_hosts:
        cmd += ["-o", f"UserKnownHostsFile={known_hosts}"]
    cmd += [host, script]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CommandError(f"SSH read-only query failed: {exc}") from exc
    if proc.returncode:
        raise CommandError(proc.stderr.strip() or f"SSH exited {proc.returncode}")
    return proc.stdout


READONLY_AUDIT = r'''printf 'hostname='; hostname
printf 'uname='; uname -a
printf 'model='; (tr -d '\000' </proc/device-tree/model 2>/dev/null || true); echo
printf 'memory='; grep '^MemTotal:' /proc/meminfo
printf 'cmdline='; cat /proc/cmdline
printf 'mtd='; cat /proc/mtd 2>/dev/null || true
printf 'mtdinfo='; (mtdinfo -a 2>&1 || true)
printf 'mtd_ecc='; for d in /sys/class/mtd/mtd*; do [ -d "$d" ] || continue; printf '%s ' "$d"; for f in ecc_strength ecc_step_size corrected_bits ecc_failures flags; do [ -r "$d/$f" ] && { printf '%s=' "$f"; cat "$d/$f"; }; done; done
printf 'root='; awk '$2=="/" {print}' /proc/mounts
printf 'eth0='; ip -o addr show dev eth0 2>/dev/null || ifconfig eth0 2>/dev/null || true
printf 'gpio='; ls -1 /dev/gpiochip* 2>/dev/null || true
printf 'leds='; ls -1 /sys/class/leds 2>/dev/null || true
printf 'storage='; df -k / 2>/dev/null | tail -n 1
'''


def cmd_detect(args: argparse.Namespace) -> int:
    local = sorted(set(glob.glob("/dev/serial/by-id/*") + glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*")))
    data = {"tool_version": __version__, "profile_candidates": [load_profile(args.profile, operation="detect").board_id],
            "local_uart_devices": local, "network_probe": "not performed"}
    if args.host:
        data["ssh_host"] = args.host
        identity = ssh_readonly(args.host,
            "printf 'hostname='; hostname; printf 'uname='; uname -a; "
            "printf 'model='; (tr -d '\\000' </proc/device-tree/model 2>/dev/null || true); echo; "
            "printf 'compatible='; (tr '\\000' ' ' </proc/device-tree/compatible 2>/dev/null || true); echo",
            args.known_hosts)
        data["read_only_identity"] = identity
        tokens = identity.lower()
        soc_match = any(token in tokens for token in ("xlnx,zynq-7000", "zynq-7000", "xc7z010"))
        board_match = "antminer" in tokens or "websdr" in tokens
        data["profile_assessment"] = {
            "profile": load_profile(args.profile, operation="detect").board_id,
            "soc_family_match": soc_match,
            "board_family_match": board_match,
            "pcb_revision_identified": False,
            "result": "probable profile candidate; physical revision requires independent evidence"
                     if soc_match and board_match else "not positively identified",
        }
        data["network_probe"] = "explicit SSH host queried with strict host-key checking"
    print(json.dumps(data, indent=2))
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    profile = load_profile(args.profile, operation="inspect")
    raw = ssh_readonly(args.host, READONLY_AUDIT, args.known_hosts)
    record = {"captured_utc": datetime.now(timezone.utc).isoformat(), "profile": profile.board_id,
              "host": args.host, "access": "SSH strict-host-key/read-only command set", "raw_output": raw}
    out = Path(args.output) if args.output else Path.cwd() / "reports" / "diagnostics" / f"{profile.board_id}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"Read-only audit saved: {out}")
    print(raw, end="")
    return 0


def _check_source_manifest(source: Path) -> str | None:
    sums = source / "SHA256SUMS"
    if not sums.exists():
        return None
    for line in sums.read_text(encoding="ascii").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            expected, rel = line.split(None, 1)
            rel = rel.lstrip(" *")
        except ValueError as exc:
            raise CommandError(f"invalid SHA256SUMS line: {line}") from exc
        path = (source / rel).resolve(strict=True)
        if not path.is_relative_to(source.resolve()) or not path.is_file():
            raise CommandError(f"unsafe/non-file backup manifest entry: {rel}")
        actual = sha256_file(path)
        if actual != expected:
            raise CommandError(f"source backup SHA256 mismatch: {rel}")
    return sha256_file(sums)


def cmd_backup(args: argparse.Namespace) -> int:
    profile = load_profile(args.profile, operation="backup")
    source = Path(args.source_dir).resolve(strict=True)
    if not source.is_dir():
        raise CommandError("backup source must be an existing directory")
    if not args.board_id.strip():
        raise CommandError("--board-id is required to bind this backup to a board instance")
    sums_hash = _check_source_manifest(source)
    output = Path(args.output).resolve()
    if output == source or source in output.parents:
        raise CommandError("backup output must not be inside its source directory")
    if output.exists() and any(output.iterdir()):
        raise CommandError(f"backup destination is not empty: {output}")
    output.mkdir(parents=True, exist_ok=True)
    files = []
    for src in sorted(p for p in source.rglob("*") if p.is_file()):
        if src.is_symlink() or not src.resolve().is_relative_to(source):
            raise CommandError(f"backup source contains a symlink/out-of-tree file: {src}")
        rel = src.relative_to(source)
        if rel.as_posix() == "SHA256SUMS":
            rel = Path("source-SHA256SUMS")
        elif rel.as_posix() == "backup-manifest.json":
            rel = Path("source-backup-manifest.json")
        dest = output / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        files.append({"file": rel.as_posix(), "size_bytes": dest.stat().st_size, "sha256": sha256_file(dest)})
    manifest = {"format": "zynqflash-backup-v1", "created_utc": datetime.now(timezone.utc).isoformat(),
                "board_profile": profile.board_id, "board_instance_id": args.board_id,
                "source_directory": str(source), "source_manifest_sha256": sums_hash,
                "acquisition": "copied existing local artifacts; no live NAND/UART operation was performed",
                "files": files}
    (output / "backup-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    lines = [f"{row['sha256']}  {row['file']}" for row in files]
    lines.append(f"{sha256_file(output / 'backup-manifest.json')}  backup-manifest.json")
    (output / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="ascii")
    print(f"Copied {len(files)} existing files into {output}; no live media was read.")
    print(f"Board instance: {args.board_id}; profile: {profile.board_id}")
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    profile = load_profile(args.profile, operation="build")
    if not (ROOT / "buildroot/upstream/Makefile").is_file():
        raise CommandError("Buildroot build tree is available only from the project checkout; run zynqflash build there")
    config = ROOT / "buildroot/external/configs/websdr_base_defconfig"
    output = ROOT / "build/zynqflash" / profile.board_id / "output"
    cmd = ["make", "-C", str(ROOT / "buildroot/upstream"), f"O={output}",
           f"BR2_EXTERNAL={ROOT / 'buildroot/external'}", "websdr_base_defconfig"]
    if args.target:
        cmd += [f"{args.target}"]
    print("Build command (reproducibility still depends on pinned sources/toolchain):")
    print(" ".join(cmd))
    if args.execute:
        proc = subprocess.run(cmd, cwd=ROOT)
        return proc.returncode
    print("Dry run. Add --execute to build locally; this never flashes the board.")
    return 0


def cmd_package(args: argparse.Namespace) -> int:
    profile = load_profile(args.profile, operation="package")
    manifest = create_package(profile, Path(args.output), args.component)
    print(f"Package created: {Path(args.output).resolve()}")
    print(f"Board profile: {profile.board_id}; artifacts: {len(manifest['artifacts'])}")
    print("No flash operation was performed.")
    return 0


def cmd_flash(args: argparse.Namespace) -> int:
    profile = load_profile(args.profile, operation="flash")
    plan = make_flash_plan(profile, Path(args.package), args.component, args.engine, args.target)
    print(json.dumps(plan.as_dict(), indent=2))
    if args.apply:
        execute_flash_plan(plan, apply=True)
    print("No write was performed. This release implements planning and verification only.")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    profile = load_profile(args.profile, operation="verify") if args.profile else None
    location = Path(args.package)
    if (location / "backup-manifest.json").exists():
        manifest = verify_backup(location, args.board_id)
        print(f"Backup verified: {manifest['board_profile']} instance={manifest['board_instance_id']}; "
              f"{len(manifest['files'])} file(s)")
        for row in manifest["files"]:
            print(f"OK {row['file']} {row['size_bytes']} bytes sha256={row['sha256']}")
    else:
        manifest = verify_package(location, profile)
        print(f"Package verified: {manifest['board_profile']}; {len(manifest['artifacts'])} artifact(s)")
        for row in manifest["artifacts"]:
            print(f"OK {row['file']} {row['size_bytes']} bytes sha256={row['sha256']}")
    return 0


def cmd_recover(args: argparse.Namespace) -> int:
    profile = load_profile(args.profile, operation="recover")
    recovery = profile.data["recovery"]
    print(f"Recovery outline for {profile.board_id} (reviewed plan only):")
    for i, step in enumerate(recovery["steps"], 1):
        print(f"{i}. {step}")
    print("Never send write/erase/saveenv commands from this outline automatically.")
    if args.execute:
        raise CommandError("UART/U-Boot recovery execution is disabled; use the verified manual procedure")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    profile = load_profile(args.profile, operation="report")
    audit = json.loads(Path(args.input).read_text(encoding="utf-8")) if args.input else None
    stamp = datetime.now(timezone.utc).isoformat()
    body = [f"# ZynqFlash diagnostic report — {profile.board_id}", "", f"Captured: {stamp}",
            "", "## Profile", "", f"- Board ID: `{profile.board_id}`",
            f"- SoC: `{profile.data['soc']['part']}`",
            f"- NAND geometry: `{profile.nand['geometry']['size_bytes']}` bytes; "
            f"{profile.nand['geometry']['page_data_bytes']}+{profile.nand['geometry']['oob_bytes']} page; "
            f"{profile.nand['geometry']['eraseblock_bytes']}` eraseblock", "",
            "## Evidence", "", ("```text\n" + audit.get("raw_output", "") + "```" if audit else
                                 "No live audit JSON supplied; profile values are references, not fresh measurements."),
            "", "## Safety", "", "This report command is read-only. Profile uncertainties are retained; "
            "it does not infer ECC compatibility or authorize flash writes.", ""]
    dest = Path(args.output)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(body), encoding="utf-8")
    print(dest)
    return 0


def _safe_console_text(data: bytes) -> str:
    text = data.decode("utf-8", errors="backslashreplace")
    return "".join(c if c in "\r\n\t" or (ord(c) >= 32 and ord(c) != 127)
                   else f"\\x{ord(c):02x}" for c in text)


def cmd_uart_audit(args: argparse.Namespace) -> int:
    print(f"UART read-only audit: {args.port} at {args.baud} 8N1")
    print("Only version, bdinfo and allowlisted boot variables are queried; traffic is not logged.")
    with UartConsole(args.port, args.baud, args.timeout) as console:
        results = console.audit()
    for command, output in results.items():
        print(f"--- {command} ---")
        print(_safe_console_text(output), end="" if output.endswith((b"\n", b"\r")) else "\n")
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="zynqflash", description="Zynq-7000 board diagnostics, backup and firmware package tool")
    parser.add_argument("--version", action="version", version=f"zynqflash {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("detect", help="list local UART devices; optional explicit SSH identity query")
    p.add_argument("--profile")
    p.add_argument("--host", help="explicit user@host; strict SSH host-key checking is always enabled")
    p.add_argument("--known-hosts", help="explicit known_hosts file; host key must already be independently verified")
    p.set_defaults(func=cmd_detect)

    p = sub.add_parser("inspect", help="collect a read-only Linux inventory over SSH")
    p.add_argument("--profile")
    p.add_argument("--host", required=True)
    p.add_argument("--known-hosts", help="explicit known_hosts file; host key must already be independently verified")
    p.add_argument("--output")
    p.set_defaults(func=cmd_inspect)

    p = sub.add_parser("backup", help="package existing local backup artifacts with a board-instance manifest")
    p.add_argument("--profile")
    p.add_argument("--source-dir", required=True)
    p.add_argument("--board-id", required=True, help="physical serial or locally assigned asset ID; never inferred")
    p.add_argument("--output", required=True)
    p.set_defaults(func=cmd_backup)

    p = sub.add_parser("build", help="prepare or execute a local Buildroot build; never flashes")
    p.add_argument("--profile")
    p.add_argument("--target", help="optional Make target (image/rootfs/kernel, depending on configured BR2 tree)")
    p.add_argument("--execute", action="store_true", help="actually invoke make")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("package", help="create a manifest/SHA256 firmware package")
    p.add_argument("--profile")
    p.add_argument("--output", required=True)
    p.add_argument("--component", action="append", required=True, metavar="NAME=PATH")
    p.set_defaults(func=cmd_package)

    p = sub.add_parser("flash", help="validate image/target and print an exact dry-run plan")
    p.add_argument("--profile")
    p.add_argument("--package", required=True)
    p.add_argument("--component", required=True)
    p.add_argument("--engine", required=True, choices=sorted(ENGINES))
    p.add_argument("--target", required=True)
    p.add_argument("--apply", action="store_true", help="requested writes are disabled in this release")
    p.set_defaults(func=cmd_flash)

    p = sub.add_parser("verify", help="verify package manifest and SHA256 values")
    p.add_argument("--profile")
    p.add_argument("--board-id", help="expected instance ID when verifying a backup")
    p.add_argument("package")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("recover", help="print the profile's recovery outline")
    p.add_argument("--profile")
    p.add_argument("--execute", action="store_true", help="not enabled; recovery stays manual")
    p.set_defaults(func=cmd_recover)

    p = sub.add_parser("report", help="render a Markdown report from profile and optional inspect JSON")
    p.add_argument("--profile")
    p.add_argument("--input")
    p.add_argument("--output", required=True)
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("uart-audit", help="read-only UART/U-Boot identity query; requires a recognized U-Boot prompt")
    p.add_argument("--port", default="/dev/ttyUSB0")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--timeout", type=float, default=2.0)
    p.set_defaults(func=cmd_uart_audit)

    p = sub.add_parser("menu", help="small interactive colored CLI menu")
    p.set_defaults(func=cmd_menu)
    return parser


def cmd_menu(args: argparse.Namespace) -> int:
    choices = [("detect", "Detect local interfaces"), ("recover", "Show recovery outline"),
               ("quit", "Exit")]
    for i, (_, label) in enumerate(choices, 1):
        print(f"\033[36m{i}.\033[0m {label}")
    try:
        choice = input("Select: ").strip()
    except EOFError:
        return 0
    selected = next((name for i, (name, _) in enumerate(choices, 1) if choice == str(i)), None)
    if selected in (None, "quit"):
        return 0
    return main([selected])


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.func(args)
    except (CommandError, FlashPlanError, ManifestError, ProfileError, UartError, OSError) as exc:
        print(f"zynqflash: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
