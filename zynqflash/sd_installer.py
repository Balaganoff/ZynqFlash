"""Offline SD front ends for the existing ZynqFlash NAND transaction engine."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial
import fcntl
import hmac
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
from urllib.parse import parse_qs

from . import backup, firmware
from .engines.nand import check_images, flash, journal, require_ram, restore
from .hardware.detect import inspect, qualify
from .manifest import sha256_file
from .profile import BoardProfile

BOARD = "antminer-s9-xc7010-v1.3"
MEDIA = Path("/media/installer")
RUNTIME = Path("/run/zynqflash")
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
SHA256 = re.compile(r"[0-9a-f]{64}")
CONFIRMATIONS = {
    "install": "INSTALL",
    "reinitialize": "ERASE DATA",
    "restore": "RESTORE NAND",
}


def load_catalog(directory):
    directory = Path(directory)
    catalog = json.loads((directory / "catalog.json").read_text())
    if catalog.get("format") != "zynqflash-sd-catalog-v1" or catalog.get("board") != BOARD:
        raise ValueError("Installer catalog format or board does not match")
    boot = catalog.get("boot_reference")
    if not isinstance(boot, dict) or not SHA256.fullmatch(boot.get("sha256", "")):
        raise ValueError("Invalid NAND boot reference")
    if type(boot.get("size")) is not int or not 0 < boot["size"] <= 4 * 1024 * 1024:
        raise ValueError("Invalid NAND boot reference size")
    entries = {}
    for row in catalog["images"]:
        key = row["id"]
        if not IDENTIFIER.fullmatch(key) or key in entries:
            raise ValueError("Invalid or duplicate image ID")
        if row["file"] != key + ".pkg" or not SHA256.fullmatch(row["sha256"]):
            raise ValueError("Invalid package name or hash")
        if row["variant"] not in {"linux", "sdr"} or not 0 < row["size"] <= 1024**3:
            raise ValueError("Invalid package variant or size")
        if not all(isinstance(row[field], str) and row[field].strip() for field in ("name", "description")):
            raise ValueError("Invalid image description")
        entries[key] = row
    if not entries:
        raise ValueError("Installer catalog is empty")
    return boot, entries


@contextmanager
def verified_package(directory, row, profile, boot, scratch):
    source = directory / row["file"]
    if source.is_symlink() or not source.is_file() or source.stat().st_size != row["size"]:
        raise ValueError("Package missing or size differs from catalog")
    if sha256_file(source) != row["sha256"]:
        raise ValueError("Package SHA-256 differs from catalog")
    with tempfile.TemporaryDirectory(prefix="package-", dir=scratch) as unpacked:
        package = Path(unpacked)
        firmware.unpack(source, package)
        record = firmware.verify(package, profile)
        check_images(profile, package, record)
        reference = package / "boot-image.bin"
        if (record["variant"] != row["variant"] or reference.stat().st_size != boot["size"]
                or sha256_file(reference) != boot["sha256"]):
            raise ValueError("Package type or NAND boot reference differs from catalog")
        yield package, record


class LocalBoard:
    """The transport interface used by the NAND engine, on the SD booted board."""

    def guard_write(self):
        if Path("/run/zynqflash-state").read_text().strip() != "ZYNQFLASH_RAM_READY":
            raise ValueError("Missing installer RAM marker")
        if self.run("devmem 0xf800025c 32").strip().lower() != "0x00000005":
            raise ValueError("SD boot straps required")
        mounts = [line.split() for line in Path("/proc/mounts").read_text().splitlines()]
        if not any(m[1] == "/" and m[2] in {"rootfs", "tmpfs"} for m in mounts):
            raise ValueError("Installer requires a RAM root")
        if not any(m[:3] == ["/dev/mmcblk0p2", str(MEDIA), "ext4"] for m in mounts):
            raise ValueError("Installer data partition not mounted")

    def run(self, script, *, timeout=60, mutate=False, check=True):
        if mutate:
            self.guard_write()
        result = subprocess.run(["/bin/sh", "-c", script], capture_output=True, text=True, timeout=timeout)
        if check and result.returncode:
            raise RuntimeError(f"Board command failed ({result.returncode}): {result.stderr.strip()} {result.stdout[-800:]}")
        return result.stdout

    def download(self, script, destination, *, timeout=1800):
        with Path(destination).open("xb") as out:
            subprocess.run(["/bin/sh", "-c", script], stdout=out, timeout=timeout, check=True)

    def upload(self, source, destination):
        self.guard_write()
        source, destination = Path(source).resolve(strict=True), Path(destination)
        if destination.parent == RUNTIME and source.is_relative_to(MEDIA / "work"):
            # Engine images already reside in private SD scratch. Avoid a second
            # copy in RAM, especially a complete logical NAND during recovery.
            if destination.is_symlink():
                destination.unlink()
            destination.symlink_to(source)
        elif destination == Path("/run/zynqflash-badblocks"):
            shutil.copyfile(source, destination)
        else:
            raise ValueError("Unsupported local staging path")


class Installer:
    def __init__(self, media=MEDIA, board=None):
        self.media = Path(media)
        self.board = board if board is not None else LocalBoard()
        self.profile = BoardProfile.load(Path(__file__).with_name("data") / (BOARD + ".json"))
        self.catalog_dir = self.media / "images"
        self.boot, self.images = load_catalog(self.catalog_dir)
        self.scratch = self.media / "work"
        self.records = self.media / "transactions"
        for folder in (self.scratch, self.records):
            folder.mkdir(mode=0o700, exist_ok=True)
    @property
    def token(self):
        path = Path("/run/zynqflash-web-code")
        return path.read_text().strip() if path.is_file() else ""

    def backups(self):
        return sorted((p.name for p in self.records.iterdir()
                       if IDENTIFIER.fullmatch(p.name) and (p / "nand-backup/backup-manifest.json").is_file()), reverse=True)

    def check_board(self):
        self.board.guard_write()
        info = require_ram(self.board)
        measured = qualify(self.profile, info)
        if info["partition_layout"] != "current":
            raise ValueError("Unsupported installer MTD layout")
        device = measured["boot-area"]["device"]
        size = self.boot["size"]
        output = self.board.run(
            f"nanddump -q --bb=skipbad -s 0 -l {size} /dev/{device} "
            f"| head -c {size} | sha256sum", timeout=120)
        if output.split()[0] != self.boot["sha256"]:
            raise ValueError("Installed FSBL/FPGA/U-Boot differs from the verified V1.3 reference")

    def perform(self, action, selection="", confirmation=""):
        if action not in {"verify", "backup", *CONFIRMATIONS}:
            raise ValueError("Unknown operation")
        if action in CONFIRMATIONS and confirmation != CONFIRMATIONS[action]:
            raise ValueError("Confirmation phrase does not match")
        with (self.scratch / "operation.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError("Another installer operation is running") from exc
            self.check_board()
            key = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)
            state = self.records / key
            state.mkdir(mode=0o700)
            log = state / "transaction.jsonl"
            (self.scratch / "last-transaction").write_text(key)
            journal(log, "operation_started", action=action)
            auditor = Path(__file__).with_name("resources") / "mtd-badblock-map.armv7"
            try:
                if action in CONFIRMATIONS:
                    geometry = self.profile.nand["geometry"]
                    backup_size = geometry["size_bytes"] // geometry["page_data_bytes"] * (
                        geometry["page_data_bytes"] + geometry["oob_bytes"])
                    root_name = self.profile.nand["installation"]["root_partition"]
                    recovery_size = self.profile.nand["partitions"][root_name]["size_bytes"] + 16 * 1024**2
                    free_bytes = shutil.disk_usage(self.scratch).free
                    if free_bytes < recovery_size + (0 if action == "restore" else backup_size):
                        raise ValueError("Insufficient SD space for the operation and its recovery staging")
                if action == "backup":
                    saved = backup.acquire(self.board, self.profile, state / "nand-backup", audit_tool=auditor)
                    if not saved["whole_nand_covered"]:
                        raise ValueError("Backup coverage incomplete")
                    journal(log, "backup_verified")
                    return f"Verified NAND backup {key}"
                if action == "restore":
                    if selection not in self.backups():
                        raise ValueError("Select an existing NAND backup")
                    saved = self.records / selection / "nand-backup"
                    restore(self.board, self.profile, saved, log=log, audit_tool=auditor)
                    return "Backup restored and verified. Power off before removing the SD."
                if selection not in self.images:
                    raise ValueError("Select an image from the catalog")
                with verified_package(self.catalog_dir, self.images[selection], self.profile, self.boot, self.scratch) as (package, _):
                    result = flash(self.board, self.profile, package, apply=action != "verify",
                                   backup_dir=state / "nand-backup", log=log, audit_tool=auditor,
                                   allow_reformat=action == "reinitialize", inherit_access=False)
                if action == "verify":
                    return "Package, board, geometry, ECC and boot compatibility verified"
                if not result.get("verified"):
                    raise ValueError("NAND readback was not verified")
                return f"NAND installation verified. Previous NAND saved as {key}. Power off before removing the SD."
            except Exception as exc:
                (state / "error.txt").write_text(str(exc) + "\n")
                raise
            finally:
                for candidate in RUNTIME.glob("*"):
                    if candidate.is_symlink():
                        candidate.unlink()
                self.board.run("sync")

    def progress(self):
        marker = self.scratch / "last-transaction"
        if not marker.is_file():
            return "No transactions yet."
        name = marker.read_text()
        if not IDENTIFIER.fullmatch(name):
            return "Opening transaction journal…"
        state = self.records / name
        parts = [state.name]
        for name in ("transaction.jsonl", "error.txt"):
            file = state / name
            if file.is_file():
                if name.endswith(".jsonl"):
                    parts.extend(json.loads(line)["event"] for line in file.read_text().splitlines(keepends=True)
                                 if line.endswith("\n"))
                else:
                    parts.append(file.read_text())
        return "\n".join(parts)


def uart(installer):
    while True:
        print(f"\nZynqFlash Installer 1.0 | Web pairing code: {installer.token or 'waiting for entropy'}\n")
        for key, row in installer.images.items():
            print(f"{key}: {row['name']} — {row['description']}")
        print("verify / install / reinitialize / backup / restore / progress / web / shell")
        try:
            action = input("> ").strip()
            if action == "shell":
                subprocess.run(["/bin/sh", "-l"])
                continue
            if action == "progress":
                print(installer.progress())
                continue
            if action == "web":
                print(installer.board.run("ip -4 addr show dev eth0", check=False))
                print("Web UI port 8080")
                continue
            if action not in {"verify", "backup", *CONFIRMATIONS}:
                print("Select a listed operation.")
                continue
            if action == "restore":
                print("Available backups:", ", ".join(installer.backups()) or "none")
            selection = input("Image or backup ID: ").strip() if action != "backup" else ""
            phrase = CONFIRMATIONS.get(action)
            confirmation = ""
            if phrase:
                if action in {"reinitialize", "restore"}:
                    print("This can replace existing user data. A new installation first saves the old NAND.")
                confirmation = input(f"Type {phrase} to proceed: ")
            print("Working. Keep power and SD connected.", flush=True)
            done = threading.Event()
            def monitor():
                previous = ""
                while not done.wait(2):
                    current = installer.progress()
                    if current != previous:
                        print(current, flush=True)
                        previous = current
            thread = threading.Thread(target=monitor, daemon=True)
            thread.start()
            try:
                print(installer.perform(action, selection, confirmation))
            finally:
                done.set()
                thread.join()
        except EOFError:
            return
        except Exception as exc:
            print(f"Error: {exc}")


class WebHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, installer, **kwargs):
        self.installer = installer
        super().__init__(*args, **kwargs)

    def page(self, body, code=200):
        response = ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                    '<title>ZynqFlash Installer</title><h1>ZynqFlash Installer 1.0</h1>' + body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(response)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; form-action 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(response)

    def do_GET(self):
        if self.path == "/progress":
            self.page('<a href="/">Menu</a><pre>' + escape(self.installer.progress()) + "</pre>")
            return
        if self.path != "/":
            self.send_error(404)
            return
        installer = self.installer
        rows = "".join(f"<li>{escape(row['name'])} — {escape(row['description'])} ({row['size'] // 1024**2} MiB)</li>"
                       for row in installer.images.values())
        choices = "".join(f'<option value="{key}">{escape(row["name"])}</option>' for key, row in installer.images.items())
        choices += "".join(f'<option value="{key}">Backup {key}</option>' for key in installer.backups())
        self.page(f"""<ul>{rows}</ul><p><a href="/progress">Installation progress</a></p>
<p>Keep power and SD connected until readback completes.</p>
<form action="/operation" method="post">
<p><label>Image or backup <select name="selection">{choices}</select></label></p>
<p><label>Operation <select name="action"><option>verify</option><option>install</option>
<option>backup</option><option>restore</option><option>reinitialize</option></select></label></p>
<p><label>Pairing code from UART <input type="password" name="code" required></label></p>
<p><label>Confirmation <input name="confirmation"></label></p>
<p>For installation type INSTALL. To allow reinitialization and erase user data type ERASE DATA.
Restoring a backup may overwrite current user data. Type RESTORE NAND to proceed.</p>
<button>Run operation</button></form><p>Maintenance shell is available on UART.</p>""")

    def do_POST(self):
        if self.path != "/operation":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096 or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                raise ValueError("Invalid form data")
            self.connection.settimeout(5)
            form = parse_qs(self.rfile.read(length).decode(), keep_blank_values=True, max_num_fields=4)
            if not self.installer.token or not hmac.compare_digest(
                    form.get("code", [""])[0].encode(), self.installer.token.encode()):
                self.send_error(403)
                return
            args = [form.get(name, [""])[0] for name in ("action", "selection", "confirmation")]
            result = self.installer.perform(*args)
            self.page('<a href="/">Menu</a><p>' + escape(result) + "</p>")
        except Exception as exc:
            self.page('<a href="/">Menu</a><p>Error: ' + escape(str(exc)) + "</p>", 400)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("frontend", choices=("uart", "web"))
    args = parser.parse_args()
    tempfile.tempdir = str(MEDIA / "work")
    installer = Installer()
    if args.frontend == "uart":
        uart(installer)
    else:
        handler = partial(WebHandler, installer=installer)
        ThreadingHTTPServer(("0.0.0.0", 8080), handler).serve_forever()


if __name__ == "__main__":
    main()
