"""Offline SD front ends for the existing ZynqFlash NAND transaction engine."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from functools import partial
import fcntl
import hashlib
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
from time import monotonic_ns
from urllib.parse import parse_qs

from . import backup, firmware
from .engines.nand import check_images, flash, journal, qualify_boot_chain, require_ram, restore
from .engines.nand import (LEGACY_V12_CHAIN_SHA256, LEGACY_V12_SCRIPT_SHA256,
                           LEGACY_V12_SCRIPT_SIZE, nand_readback)
from .hardware.detect import inspect, qualify
from .manifest import sha256_file
from .profile import BoardProfile
from .sd_language import preferred_language, translate

BOARD = "antminer-s9-xc7010-v1.3"
SUPPORTED_BOARDS = ("antminer-s9-xc7010-v1.2", BOARD)
MEDIA = Path("/media/installer")
RUNTIME = Path("/run/zynqflash")
SD_BOOT_MOUNT = Path("/run/zynqflash-sd-boot")
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
SHA256 = re.compile(r"[0-9a-f]{64}")
CONFIRMATIONS = {
    "install": "INSTALL",
    "reinitialize": "ERASE DATA",
    "restore": "RESTORE NAND",
    "delete": "DELETE BACKUP",
    "delete-all": "DELETE ALL BACKUPS",
}
FLASH_ACTIONS = {"install", "reinitialize", "restore"}

EVENT_LABELS = {
    "checking_board": "Проверяем плату, разметку и загрузчик",
    "checking_package": "Проверяем SHA-256 пакета",
    "backup_reading": "Читаем NAND для резервной копии",
    "backup_checking": "Проверяем целостность резервной копии",
    "restoring_nand": "Записываем резервную копию и сверяем NAND",
    "preflight": "Проверяем образ и совместимость платы",
    "nand_health_checked": "Проверены NAND и коррекция ошибок",
    "backup_verified": "Резервная копия проверена",
    "writing_nand": "Записываем систему и переинициализируем раздел NAND",
    "reading_nand": "Читаем записанные данные для сверки",
    "root_ubi_recreated": "Системный раздел NAND записан",
    "root_volume_updated": "Системный том обновлён",
    "ubifs_readback_ok": "Содержимое системного тома сверено",
    "slot_readback_ok": "Загрузочный компонент записан и сверён",
    "finalizing_installation": "Настраиваем установленную систему и закрываем тома NAND",
    "installation_verified": "Запись NAND проверена",
    "recovery_readback_verified": "Восстановленная NAND проверена",
    "flash_failed": "Установка прервана",
    "automatic_rollback_verified": "Предыдущее состояние восстановлено",
    "rollback_failed": "Автоматическое восстановление не удалось",
}

OPERATION_STAGES = {
    "reinitialize": ("checking_board", "checking_package", "backup_reading", "backup_checking",
                     "nand_health_checked", "writing_nand", "root_ubi_recreated", "reading_nand",
                     "slots_verifying", "finalizing_installation"),
    "backup": ("checking_board", "backup_reading", "backup_checking"),
    "restore": ("checking_board", "backup_checking", "restoring_nand"),
    "verify-backup": ("checking_board", "backup_checking"),
}
EVENT_LABELS["slots_verifying"] = "Записываем и сверяем загрузочные компоненты"

def measured_progress(action, rows, state):
    stages = OPERATION_STAGES.get(action, ())
    stage_index, latest = -1, {}
    for row in rows:
        if row["event"] in stages:
            index = stages.index(row["event"])
            if index >= stage_index:
                stage_index, latest = index, row
    total = latest.get("total_bytes")
    processed = latest.get("processed_bytes", 0)
    fraction = min(processed, total) / total if total else None
    overall = int((stage_index + (fraction or 0)) * 100 / len(stages)) if stage_index >= 0 else 0
    return {"label": EVENT_LABELS.get(latest.get("event"), ""),
            "processed_bytes": processed, "total_bytes": total,
            "stage_percent": int(fraction * 100) if fraction is not None else None,
            "overall_percent": 100 if state == "done" else min(overall, 99)}
def event_label(row):
    label = EVENT_LABELS[row["event"]]
    if row["event"] == "nand_health_checked" and "corrected_bits" in row:
        corrected = sum(count or 0 for count in row["corrected_bits"].values())
        return f"{label}. Исправлено битов ECC: {corrected}. Неисправимых ошибок: {row['ecc_failures']}."
    return label


def v12_factory_profile(v12, fixed_slots):
    """V1.2 factory U-Boot uses fixed kernel/DTB slots like the V1.3 chain."""
    data = deepcopy(fixed_slots.data)
    for field in ("board", "memory", "identification"):
        data[field] = deepcopy(v12.data[field])
    data["boot"]["memory_bytes"] = data["memory"]["ddr_bytes"]
    data["boot"]["source_report"] = "V1.2 stock NAND UART and boot-area readback"
    nand = data["storage"]["nand"]
    nand.pop("legacy_partitions", None)
    nand["installation"]["ubi_bad_peb_reserve_evidence"] = "Stock V1.2 UBI UART reported 40 PEB"
    profile = replace(v12, data=data)
    profile.validate()
    return profile


def v12_uses_ubifs_boot(board, boot_device):
    if nand_readback(board, boot_device, 0, 0x400000) != LEGACY_V12_CHAIN_SHA256:
        return False
    script = nand_readback(board, boot_device, 0x9c0000, LEGACY_V12_SCRIPT_SIZE)
    if script != LEGACY_V12_SCRIPT_SHA256:
        raise ValueError("Сценарий загрузки V1.2 на NAND отличается от проверенного")
    return True


def select_sd_layout():
    board = LocalBoard()
    inventory = inspect(board)
    profile = Installer.detect_profile(inventory)
    legacy_catalog = MEDIA / "images" / SUPPORTED_BOARDS[0] / "legacy-ubifs"
    if profile.board_id != SUPPORTED_BOARDS[0] or not legacy_catalog.is_dir():
        return False
    boot_device = qualify(profile, inventory.copy())["boot-area"]["device"]
    use_ubifs = v12_uses_ubifs_boot(board, boot_device)
    current_ubifs = profile.data["boot"]["kernel_format"] == "zImage"
    if not current_ubifs and not use_ubifs:
        return False

    # U-Boot on the common SD chain only probes DDR. A one-shot FAT flag
    # lets it load the other FIT after Linux has identified the NAND chain.
    mountpoint = SD_BOOT_MOUNT
    mountpoint.mkdir(exist_ok=True)
    subprocess.run(["mount", "-t", "vfat", "-o", "nosuid,nodev,noexec",
                    "/dev/mmcblk0p1", mountpoint], check=True)
    try:
        marker = mountpoint / "ZFUBIFS.FLG"
        if current_ubifs:
            marker.unlink(missing_ok=True)
        else:
            (mountpoint / "installer-V1.2-UBIFS.itb").stat()
            marker.write_bytes(b"ZFBS")
    finally:
        subprocess.run(["umount", mountpoint], check=True)
    return current_ubifs != use_ubifs


def load_catalog(directory, board=BOARD):
    directory = Path(directory)
    catalog = json.loads((directory / "catalog.json").read_text())
    if catalog.get("format") != "zynqflash-sd-catalog-v1" or catalog.get("board") != board:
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
def verified_package(directory, row, profile, boot, scratch, *, log=None):
    source = directory / row["file"]
    if source.is_symlink() or not source.is_file() or source.stat().st_size != row["size"]:
        raise ValueError("Package missing or size differs from catalog")
    def report(count):
        if count % (8 * 1024**2) == 0 or count == row["size"]:
            journal(log, "checking_package", processed_bytes=count, total_bytes=row["size"])
    report(0)
    if sha256_file(source, progress=report) != row["sha256"]:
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

    diagnostics = None

    def record_stderr(self, script, stderr):
        if self.diagnostics is not None and stderr:
            try:
                with self.diagnostics.open("a", encoding="utf-8") as log:
                    log.write(f"$ {script.strip()}\n{stderr.rstrip()}\n")
            except OSError:
                # A diagnostic file must not interrupt a NAND transaction.
                pass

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
        try:
            result = subprocess.run(["/bin/sh", "-c", script], capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            stderr = (exc.stderr or b"").decode(errors="replace")[-1800:]
            stdout = (exc.stdout or b"").decode(errors="replace")[-800:]
            raise RuntimeError(
                f"Команда платы превысила лимит {timeout} с\n{script.strip()}\n{stderr}\n{stdout}"
            ) from exc
        self.record_stderr(script, result.stderr)
        if check and result.returncode:
            raise RuntimeError(
                f"Команда платы завершилась с кодом {result.returncode}\n"
                f"{script.strip()}\n"
                f"{result.stderr.strip()[-1800:]}\n{result.stdout.strip()[-800:]}"
            )
        return result.stdout

    def download(self, script, destination, *, timeout=1800):
        with Path(destination).open("xb") as out:
            result = subprocess.run(["/bin/sh", "-c", script], stdout=out, stderr=subprocess.PIPE,
                                    text=True, timeout=timeout)
        self.record_stderr(script, result.stderr)
        if result.returncode:
            raise RuntimeError(
                f"Чтение NAND завершилось с кодом {result.returncode}\n"
                f"{script.strip()}\n{result.stderr.strip()[-1800:]}"
            )

    def download_measured(self, script, destination, progress, *, timeout=1800):
        destination = Path(destination)
        deadline = monotonic_ns() + timeout * 10**9
        with destination.open("xb") as out:
            with subprocess.Popen(["/bin/sh", "-c", script], stdout=out, stderr=subprocess.PIPE,
                                  text=True) as process:
                while True:
                    try:
                        _, stderr = process.communicate(timeout=1)
                        break
                    except subprocess.TimeoutExpired:
                        if monotonic_ns() >= deadline:
                            process.kill()
                            _, stderr = process.communicate()
                            self.record_stderr(script, stderr)
                            raise RuntimeError(f"Чтение NAND превысило лимит {timeout} с\n{script}\n{stderr[-1800:]}")
                        progress(destination.stat().st_size)
                self.record_stderr(script, stderr)
                if process.returncode:
                    raise RuntimeError(f"Чтение NAND завершилось с кодом {process.returncode}\n{script}\n{stderr[-1800:]}")
        progress(destination.stat().st_size)

    def hash_volume(self, device, length, progress):
        with Path(device).open("rb") as stream:
            digest = hashlib.sha256()
            processed = 0
            while processed < length:
                block = stream.read(min(1024**2, length - processed))
                if not block:
                    raise RuntimeError(f"Неполное чтение {device}: {processed}/{length} байт")
                digest.update(block)
                processed += len(block)
                if processed % (8 * 1024**2) == 0 or processed == length:
                    progress(processed)
        return digest.hexdigest()

    def format_ubi(self, script, total, block_size, progress, *, timeout=600):
        self.guard_write()
        deadline = monotonic_ns() + timeout * 10**9
        pattern = re.compile(rb"ubiformat: (?:flashing|formatting) eraseblock (\d+) --")
        with tempfile.TemporaryFile(dir="/run") as writer:
            with Path(f"/proc/self/fd/{writer.fileno()}").open("rb") as reader:
                with subprocess.Popen(["/bin/sh", "-c", script], stdout=writer,
                                      stderr=subprocess.STDOUT) as process:
                    fragment = b""
                    last = -1
                    while True:
                        try:
                            status = process.wait(timeout=1)
                        except subprocess.TimeoutExpired:
                            status = None
                        chunk = fragment + reader.read()
                        lines = re.split(rb"[\r\n]", chunk)
                        fragment = lines.pop()
                        indexes = [int(match[1]) for line in lines if (match := pattern.search(line))]
                        if indexes and (visited := max(indexes)) > last:
                            last = visited
                            # The utility announces each PEB before touching it.
                            progress(min(visited * block_size, total - block_size))
                        if status is not None or monotonic_ns() >= deadline:
                            break
                    if status is None:
                        process.kill()
                        process.wait()
                    reader.seek(0)
                    diagnostics = re.sub(rb"ubiformat: (?:flashing|formatting) eraseblock [^\r\n]*[\r\n]*",
                                         b"", reader.read()).decode(errors="replace").strip()
                    self.record_stderr(script, diagnostics)
                    if status != 0:
                        reason = f"код {status}" if status is not None else f"лимит {timeout} с"
                        raise RuntimeError(f"Форматирование NAND: {reason}\n{script}\n{diagnostics[-1800:]}")
        progress(total)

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
        inventory = inspect(self.board)
        self.profile = self.detect_profile(inventory)
        self.nand_model = inventory.get("nand_model", "Модель не определена")
        self.catalog_dir = self.media / "images"
        profile_catalog = self.catalog_dir / self.profile.board_id
        if profile_catalog.is_dir():
            self.catalog_dir = profile_catalog
        if self.profile.board_id == SUPPORTED_BOARDS[0] and self.profile.data['boot']['kernel_format'] == 'zImage':
            boot = qualify(self.profile, inventory.copy())['boot-area']['device']
            if v12_uses_ubifs_boot(self.board, boot):
                legacy_catalog = self.catalog_dir / 'legacy-ubifs'
                if not legacy_catalog.is_dir():
                    raise ValueError('На SD отсутствуют пакеты для загрузки V1.2 из UBIFS')
                self.catalog_dir = legacy_catalog
        self.boot, self.images = load_catalog(self.catalog_dir, self.profile.board_id)
        self.scratch = self.media / "work"
        self.records = self.media / "transactions"
        for folder in (self.scratch, self.records):
            folder.mkdir(mode=0o700, exist_ok=True)
        self.form_lock = threading.Lock()
        self.form_revision = str(monotonic_ns())
        self.web_job = None

    def start_web_job(self, action, selection, confirmation):
        if self.web_job and self.web_job["state"] == "running":
            raise ValueError("Уже выполняется другая операция")
        if action == "reinitialize" and selection not in self.images:
            raise ValueError("Выберите образ прошивки")
        if action in {"restore", "delete", "verify-backup"} and selection not in self.backups():
            raise ValueError("Выберите существующую резервную копию")
        marker = self.scratch / "last-transaction"
        previous = marker.read_text() if marker.is_file() else ""
        job = {"id": str(monotonic_ns()), "state": "running", "message": "", "previous": previous, "action": action}
        self.web_job = job

        def execute():
            try:
                result = self.perform(action, selection, confirmation)
                message = {
                    "reinitialize": "Установка завершена успешно. Выключите питание, извлеките SD-карту, переключите перемычку на NAND и включите плату.",
                    "backup": "Резервная копия создана и проверена",
                    "verify-backup": "Целостность резервной копии подтверждена",
                    "restore": "NAND восстановлена и проверена. Выключите питание перед извлечением SD-карты",
                    "delete": "Резервная копия удалена",
                    "delete-all": "Резервные копии удалены",
                }.get(action, result)
                job.update(state="done", message=message)
            except Exception as exc:
                job.update(state="error", message=str(exc))

        threading.Thread(target=execute, name="nand-operation", daemon=True).start()
        return job["id"]


    @staticmethod
    def detect_profile(info):
        candidates = []
        reasons = []
        data = Path(__file__).with_name("data")
        v12, v13 = (BoardProfile.load(data / (board_id + ".json")) for board_id in SUPPORTED_BOARDS)
        for profile in (v12, v12_factory_profile(v12, v13), v13):
            try:
                qualify(profile, info.copy())
            except ValueError as exc:
                reasons.append(f"{profile.board_id} ({profile.data['boot']['kernel_format']}): {exc}")
            else:
                candidates.append(profile)
        if len(candidates) != 1:
            raise ValueError("Cannot uniquely identify the board. " + "; ".join(reasons))
        return candidates[0]

    def backups(self):
        return sorted((p.name for p in self.records.iterdir()
                       if IDENTIFIER.fullmatch(p.name) and not p.is_symlink()
                       and (p / "nand-backup/backup-manifest.json").is_file()), reverse=True)

    def backup_label(self, key, language="en"):
        directory = self.records / key / "nand-backup"
        manifest = json.loads((directory / "backup-manifest.json").read_text())
        date = datetime.fromisoformat(manifest["created_utc"])
        unknown_date = "Время создания неизвестно" if language == "ru" else "Date unavailable"
        created = date.strftime("%Y-%m-%d %H:%M UTC") if date.year >= 2020 else unknown_date
        size = sum(path.stat().st_size for path in directory.iterdir() if path.is_file())
        unit = "МиБ" if language == "ru" else "MiB"
        return f"{created} · {manifest['board_profile']} · {size // 1024**2} {unit}"

    @contextmanager
    def operation_lock(self):
        with (self.scratch / "operation.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError("Another installer operation is running") from exc
            yield

    def download_backup(self, selection, destination):
        with self.operation_lock():
            if selection not in self.backups():
                raise ValueError("Select an existing NAND backup")
            saved = self.records / selection / "nand-backup"
            backup.verify(saved)
            with tarfile.open(fileobj=destination(), mode="w|") as archive:
                archive.add(saved, arcname=selection)

    def check_board(self, *, verify_boot=True):
        self.board.guard_write()
        info = require_ram(self.board)
        measured = qualify(self.profile, info)
        if info["partition_layout"] != "current":
            raise ValueError("Unsupported installer MTD layout")
        if (info.get("nand_id") != "2c:da" or
                str(info.get("nand_model", "")).split()[-1:] != self.profile.nand["model"].split()[-1:]):
            raise ValueError(f"Микросхема NAND не подтверждена: {info.get('nand_id', 'ID неизвестен')}, {self.nand_model}")
        if not verify_boot:
            return
        qualify_boot_chain(self.board, self.profile, measured["boot-area"]["device"], self.boot)

    def perform(self, action, selection="", confirmation=""):
        if action not in {"verify", "backup", "verify-backup", *CONFIRMATIONS}:
            raise ValueError("Unknown operation")
        if action in CONFIRMATIONS and confirmation != CONFIRMATIONS[action]:
            raise ValueError("Confirmation phrase does not match")
        with self.operation_lock():
            if action in {"delete", "delete-all"}:
                selections = self.backups()
                if action == "delete":
                    if selection not in selections:
                        raise ValueError("Select an existing NAND backup")
                    selections = [selection]
                for item in selections:
                    shutil.rmtree(self.records / item / "nand-backup")
                return f"Deleted {len(selections)} backup(s)."
            now = datetime.now(timezone.utc)
            date = now.strftime("%Y%m%d-%H%M%S") if now.year >= 2020 else "date-unknown"
            key = date + "-" + secrets.token_hex(5)
            state = self.records / key
            state.mkdir(mode=0o700)
            log = state / "transaction.jsonl"
            (self.scratch / "last-transaction").write_text(key)
            journal(log, "operation_started", action=action)
            auditor = Path(__file__).with_name("resources") / "mtd-badblock-map.armv7"
            self.board.diagnostics = state / "commands.stderr.log"
            try:
                journal(log, "checking_board")
                if action == "verify-backup":
                    if selection not in self.backups():
                        raise ValueError("Выберите существующую резервную копию")
                    backup.verify(self.records / selection / "nand-backup", log=log)
                    journal(log, "backup_verified")
                    return "Целостность резервной копии подтверждена"
                self.check_board(verify_boot=action != "backup")
                if action in FLASH_ACTIONS | {"backup"}:
                    geometry = self.profile.nand["geometry"]
                    backup_size = geometry["size_bytes"] // geometry["page_data_bytes"] * (
                        geometry["page_data_bytes"] + geometry["oob_bytes"])
                    root_name = self.profile.nand["installation"]["root_partition"]
                    recovery_size = self.profile.nand["partitions"][root_name]["size_bytes"] + 16 * 1024**2
                    free_bytes = shutil.disk_usage(self.scratch).free
                    required = (0 if action == "backup" else recovery_size) + (0 if action == "restore" else backup_size)
                    if free_bytes < required:
                        raise ValueError("Insufficient SD space for the operation and its recovery staging")
                if action == "backup":
                    saved = backup.acquire(self.board, self.profile, state / "nand-backup", audit_tool=auditor, log=log)
                    if not saved["whole_nand_covered"]:
                        raise ValueError("Backup contains visible MTD partitions only. Whole NAND coverage was unavailable.")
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
                with verified_package(self.catalog_dir, self.images[selection], self.profile, self.boot, self.scratch, log=log) as (package, _):
                    result = flash(self.board, self.profile, package, apply=action != "verify",
                                   backup_dir=state / "nand-backup", log=log, audit_tool=auditor,
                                   allow_reformat=action == "reinitialize", inherit_access=False,
                                   reset_data=action == "reinitialize")
                if action == "verify":
                    return "Package, board, geometry, ECC and boot compatibility verified"
                if not result.get("verified"):
                    raise ValueError("NAND readback was not verified")
                return f"NAND installation verified. Previous NAND saved as {key}. Power off before removing the SD."
            except Exception as exc:
                rows = self.journal_events(key)
                stage = next((event_label(row) for row in reversed(rows)
                              if row["event"] in EVENT_LABELS and row["event"] not in
                              {"flash_failed", "rollback_failed", "automatic_rollback_verified"}), "Подготовка")
                recovery = [event_label(row) + (f": {row['error']}" if "error" in row else "") for row in rows
                            if row["event"] in {"rollback_failed", "automatic_rollback_verified"}]
                message = "\n".join([stage, str(exc), *recovery, f"Журнал на SD: transactions/{key}/"])
                (state / "error.txt").write_text(message + "\n")
                raise RuntimeError(message) from exc
            finally:
                self.board.diagnostics = None
                for candidate in RUNTIME.glob("*"):
                    if candidate.is_symlink():
                        candidate.unlink()
                failed = sys.exc_info()[0] is not None
                try:
                    self.board.run("sync")
                except Exception as exc:
                    journal(log, "sync_failed", error=str(exc))
                    if not failed:
                        message = f"Заключительная синхронизация: {exc}\nЖурнал на SD: transactions/{key}/"
                        (state / "error.txt").write_text(message + "\n")
                        raise RuntimeError(message) from exc
                finally:
                    journal(log, "operation_finished")

    def progress(self):
        marker = self.scratch / "last-transaction"
        if not marker.is_file():
            return "No transactions yet."
        name = marker.read_text()
        if not IDENTIFIER.fullmatch(name):
            return "Opening transaction journal…"
        state = self.records / name
        parts = [state.name, *(row["event"] for row in self.journal_events(state.name))]
        if (state / "error.txt").is_file():
            parts.append((state / "error.txt").read_text())
        return "\n".join(parts)

    def journal_events(self, key):
        if not IDENTIFIER.fullmatch(key):
            return []
        path = self.records / key / "transaction.jsonl"
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text().splitlines(keepends=True) if line.endswith("\n")]


def ipv4_address(board):
    match = re.search(r"\binet ([^/\s]+)", board.run("ip -4 -o addr show dev eth0", check=False))
    return match[1] if match else ""


def uart(installer):
    menu = (
        ("reinitialize", "Install firmware"), ("backup", "Create a backup"),
        ("restore", "Restore a backup"), ("delete", "Delete selected backup"),
        ("delete-all", "Delete all backups"), ("progress", "Device status"),
        ("shell", "Root maintenance shell. Type exit to return to the menu."),
    )
    while True:
        print(f"\nZynqFlash Installer 1.0 | {installer.profile.board_id}")
        address = ipv4_address(installer.board)
        print(address or "Waiting for an IPv4 address")
        print("UART root access is available. For SSH, set a password using zynqflash-ssh-password in menu option 7.")
        for number, (_, label) in enumerate(menu, 1):
            print(f"{number}. {label}")
        try:
            choice = input("Select an action: ").strip()
            if not choice.isdecimal() or not 1 <= int(choice) <= len(menu):
                print("Enter a menu item number.")
                continue
            action, label = menu[int(choice) - 1]
            print(label, flush=True)
            if action == "shell":
                subprocess.run(["/bin/sh", "-i"])
                continue
            if action == "progress":
                events = installer.progress().splitlines()[1:]
                print(translate("\n".join(EVENT_LABELS[e] for e in events if e in EVENT_LABELS), "en") or "Ready")
                continue
            selection = ""
            if action in {"reinitialize", "restore", "delete"}:
                choices = ([(key, installer.backup_label(key)) for key in installer.backups()]
                           if action != "reinitialize" else
                           [(key, row["name"]) for key, row in installer.images.items()])
                if not choices:
                    print("No backups available.")
                    continue
                for number, (_, name) in enumerate(choices, 1):
                    print(f"{number}. {name}")
                choice = input("Select a number or press Enter to cancel: ").strip()
                if not choice.isdecimal() or not 1 <= int(choice) <= len(choices):
                    continue
                selection, name = choices[int(choice) - 1]
                print(f"Selected: {name}")
            phrase = CONFIRMATIONS.get(action, "")
            if phrase:
                warning = ("The system and user data in NAND will be replaced."
                           if action in {"reinitialize", "restore"} else "The selected backups will be removed from the card.")
                print(warning)
                if input("Confirm? [y/N]: ").strip().lower() != "y":
                    print("Cancelled.")
                    continue
            print("Operation started. Leave the power and SD card connected.", flush=True)
            done = threading.Event()
            previous = installer.progress()

            def monitor():
                nonlocal previous
                while not done.wait(2):
                    current = installer.progress()
                    if current != previous:
                        rows = installer.journal_events(current.splitlines()[0])
                        start = len(previous.splitlines()) - 1 if previous.splitlines()[0] == current.splitlines()[0] else 0
                        latest = {}
                        for row in rows[start:]:
                            if row["event"] in EVENT_LABELS:
                                latest[row["event"]] = row
                        for row in latest.values():
                            label = translate(event_label(row), "en")
                            if total := row.get("total_bytes"):
                                count = row["processed_bytes"]
                                label += f" — {100 * count // total}% ({count // 1024**2} / {total // 1024**2} MiB)"
                            print(label, flush=True)
                        previous = current

            thread = threading.Thread(target=monitor, daemon=True)
            thread.start()
            try:
                installer.perform(action, selection, phrase)
                print("Operation completed successfully.")
                if action in {"reinitialize", "restore"}:
                    print("NAND verified. Power off, remove the SD card, switch the jumper to NAND, then power on.")
            finally:
                done.set()
                thread.join()
        except EOFError:
            return
        except Exception as exc:
            print(f"Error: {translate(str(exc), 'en')}")


class WebHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, installer, **kwargs):
        self.installer = installer
        super().__init__(*args, **kwargs)

    def log_message(self, *args):
        pass

    def send_content(self, response, content_type, code=200):
        response = response.encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(response)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(response)

    def json(self, data, code=200):
        self.send_content(json.dumps(data, ensure_ascii=False), "application/json; charset=utf-8", code)

    def page(self, body, code=200):
        self.send_content(body, "text/html; charset=utf-8", code)

    def do_GET(self):
        language = preferred_language(self.headers.get("Cookie", ""), self.headers.get("Accept-Language", ""))
        if self.path == "/installer.js":
            script = Path(__file__).with_name("resources").joinpath("installer.js").read_text(encoding="utf-8")
            self.send_content(translate(script, language),
                              "text/javascript; charset=utf-8")
            return
        if self.path == "/api/backups":
            installer = self.installer
            self.json({"free": shutil.disk_usage(installer.media).free // 1024**2,
                       "copies": [{"key": key, "label": installer.backup_label(key, language)}
                                  for key in installer.backups()]})
            return
        if self.path.partition("?")[0] == "/api/status":
            job = self.installer.web_job
            requested = parse_qs(self.path.partition("?")[2]).get("job", [""])[0]
            marker = self.installer.scratch / "last-transaction"
            current = marker.read_text() if marker.is_file() else ""
            if not job or (job["state"] != "running" and requested != job["id"]):
                external = self.installer.journal_events(current)
                try:
                    with self.installer.operation_lock():
                        active = False
                except ValueError:
                    active = True
                finished = bool(external and external[-1]["event"] == "operation_finished")
                if not external or (not (active and not finished) and not (finished and requested == current)):
                    self.json({"state": "ready"})
                    return
                error = self.installer.records / current / "error.txt"
                message = error.read_text() if finished and error.is_file() else ""
                job = {"id": current, "previous": "", "action": external[0]["action"],
                       "state": ("error" if message else "done") if finished else "running", "message": message}
            rows = self.installer.journal_events(current) if current and current != job["previous"] else []
            events = [row["event"] for row in rows]
            phase = "write" if any(line in {"writing_nand", "reading_nand"} for line in events) else "check"
            events = [event_label(row) + (f' · {row["size_bytes"]:,} байт' if "size_bytes" in row else "")
                      for row in rows if row["event"] in EVENT_LABELS]
            events = list(dict.fromkeys(events))
            progress = measured_progress(job["action"], rows, job["state"])
            progress["label"] = translate(progress["label"], language)
            self.json({"id": job["id"], "state": job["state"], "message": translate(job["message"], language),
                       "phase": phase, "events": [translate(event, language) for event in events[-8:]],
                       "progress": progress})
            return
        if self.path.startswith("/backup/"):
            key = self.path.removeprefix("/backup/")
            def destination():
                self.send_response(200)
                self.send_header("Content-Type", "application/x-tar")
                self.send_header("Content-Disposition", f'attachment; filename="zynqflash-{key}.tar"')
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return self.wfile
            try:
                self.installer.download_backup(key, destination)
            except (ValueError, OSError) as exc:
                if not isinstance(exc, (BrokenPipeError, ConnectionResetError)):
                    self.page("<p>" + escape(translate(str(exc), language)) + "</p>", 409)
            return
        if self.path != "/":
            self.send_error(404)
            return
        installer = self.installer
        choices = "".join(f'<option value="{key}" data-description="{escape(translate(row["description"], language))}">{escape(row["name"])}</option>'
                          for key, row in installer.images.items())
        copies = "".join(f'<option value="{key}">{escape(installer.backup_label(key, language))}</option>'
                         for key in installer.backups())
        board = installer.profile.board_id.rsplit("-", 1)[1].upper()
        memory = "1 ГиБ" if board == "V1.2" else "512 МиБ"
        free = shutil.disk_usage(installer.media).free // 1024**2
        nand_size = installer.profile.nand["geometry"]["size_bytes"] // 1024**2
        template = Path(__file__).with_name("resources").joinpath("installer.html").read_text(encoding="utf-8")
        fields = {"IMAGE_OPTIONS": choices, "BACKUP_OPTIONS": copies, "BOARD": board, "LANG": language,
                  "MEMORY": translate(memory, language), "FREE": str(free),
                  "NAND_MODEL": escape(translate(installer.nand_model, language)),
                  "NAND_SIZE": str(nand_size), "REVISION": installer.form_revision}
        self.page(re.sub(r"@@([A-Z_]+)@@", lambda match: fields[match[1]], translate(template, language)))

    def do_POST(self):
        if self.path != "/operation":
            self.send_error(404)
            return
        language = preferred_language(self.headers.get("Cookie", ""), self.headers.get("Accept-Language", ""))
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096 or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                raise ValueError("Invalid form data")
            self.connection.settimeout(5)
            form = parse_qs(self.rfile.read(length).decode(), keep_blank_values=True, max_num_fields=4)
            host = self.headers.get("Host")
            allowed_hosts = {self.connection.getsockname()[0], "zynqflash-installer.local"}
            if (host not in allowed_hosts or self.headers.get("Origin") != f"http://{host}"
                    or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"):
                self.send_error(403)
                return
            if any(len(values) != 1 for values in form.values()):
                raise ValueError("Invalid repeated form field")
            args = [form.get(name, [""])[0] for name in ("action", "selection", "confirmation")]
            action, selection, confirmation = args
            if action not in {"reinitialize", "backup", "verify-backup", "restore", "delete", "delete-all"}:
                raise ValueError("Неизвестная операция")
            if action in CONFIRMATIONS and confirmation != "yes":
                raise ValueError("Требуется подтверждение")
            with self.installer.form_lock:
                if form.get("revision", [""])[0] != self.installer.form_revision:
                    self.json({"message": translate("Форма устарела. Откройте страницу заново", language)}, 409)
                    return
                identifier = self.installer.start_web_job(action, selection, CONFIRMATIONS.get(action, ""))
                self.installer.form_revision = str(monotonic_ns())
                revision = self.installer.form_revision
            self.json({"id": identifier, "revision": revision}, 202)
        except Exception as exc:
            self.json({"message": translate(str(exc), language)}, 400)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("frontend", choices=("uart", "web", "select-layout"))
    args = parser.parse_args()
    if args.frontend == "select-layout":
        if select_sd_layout():
            sys.exit(10)
        return
    tempfile.tempdir = str(MEDIA / "work")
    installer = Installer()
    if args.frontend == "uart":
        uart(installer)
    else:
        handler = partial(WebHandler, installer=installer)
        ThreadingHTTPServer(("0.0.0.0", 80), handler).serve_forever()


if __name__ == "__main__":
    main()
