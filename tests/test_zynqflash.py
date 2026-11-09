from __future__ import annotations

import json
import contextlib
import io
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from zynqflash.engines.plan import FlashPlanError, make_flash_plan
from zynqflash.hardware.uart import UartConsole, UartError, validate_readonly_command
from zynqflash.manifest import ManifestError, create_package, verify_backup, verify_package
from zynqflash.profile import BoardProfile, ProfileError
from zynqflash.simulators import FakeUart, parse_uboot_identity

ROOT = Path(__file__).resolve().parents[1]
PROFILE_PATH = ROOT / "profiles/antminer-s9-xc7010-v1.2.json"


def synthetic_ubi(eraseblock: int = 131072, vid_offset: int = 2048, data_offset: int = 4096) -> bytes:
    block = bytearray(b"\xff" * eraseblock)
    ec = bytearray(64)
    ec[:4] = b"UBI#"
    ec[4] = 1
    struct.pack_into(">II", ec, 16, vid_offset, data_offset)
    struct.pack_into(">I", ec, 60, zlib.crc32(ec[:60]) ^ 0xFFFFFFFF)
    block[:64] = ec
    return bytes(block)


class ProfileTests(unittest.TestCase):
    def test_board_geometry_and_partitions(self):
        p = BoardProfile.load(PROFILE_PATH)
        packaged_profile = ROOT / "zynqflash/data/antminer-s9-xc7010-v1.2.json"
        self.assertEqual(json.loads(packaged_profile.read_text()), json.loads(PROFILE_PATH.read_text()))
        g = p.nand["geometry"]
        self.assertEqual(g["size_bytes"], 256 * 1024 * 1024)
        self.assertEqual(g["page_data_bytes"] + g["oob_bytes"], 2112)
        self.assertEqual(g["eraseblock_bytes"] * g["eraseblocks"], g["size_bytes"])
        self.assertEqual(p.nand["partitions"]["ubi"]["offset_bytes"], 32 * 1024 * 1024)

    def test_v13_is_qualified_from_stage13_physical_evidence(self):
        candidate = ROOT / "profiles/antminer-s9-xc7010-v1.3.json"
        for operation in ("general", "package", "flash", "recover", "build"):
            p = BoardProfile.load(candidate, operation=operation)
            self.assertEqual(p.data["qualification"]["state"], "qualified")
            self.assertTrue(p.data["flash_policy"]["execution_enabled"])

    def test_v13_packaged_profile_matches_verified_hardware_profile(self):
        candidate = ROOT / "profiles/antminer-s9-xc7010-v1.3.json"
        packaged = ROOT / "zynqflash/data/antminer-s9-xc7010-v1.3.json"
        self.assertEqual(json.loads(candidate.read_text()), json.loads(packaged.read_text()))
        profile = BoardProfile.load(packaged)
        self.assertEqual(profile.data["memory"]["ddr_bytes"], 512 * 1024 * 1024)
        self.assertEqual(profile.nand["geometry"]["eraseblocks"], 2048)
        self.assertEqual(profile.nand["installation"]["root_partition"], "rootfs-ubi")

    def test_rejects_partition_overlap_or_misalignment(self):
        data = json.loads(PROFILE_PATH.read_text())
        data["storage"]["nand"]["partitions"]["ubi"]["offset_bytes"] += 1
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "bad.json"
            path.write_text(json.dumps(data))
            with self.assertRaises(ProfileError):
                BoardProfile.load(path)


class SimulatorTests(unittest.TestCase):
    def test_fake_uart_and_uboot_transcript(self):
        uart = FakeUart(b"U-Boot 2022.01 (Sep 20 2022)\r\nZynq> ")
        transcript = uart.read(128)
        identity = parse_uboot_identity(transcript)
        self.assertEqual(identity["uboot_version"], "2022.01")
        self.assertTrue(identity["prompt_seen"])
        self.assertEqual(uart.write(b"version\r"), 8)
        self.assertEqual(bytes(uart.tx), b"version\r")
        uart.close()


class UartPolicyTests(unittest.TestCase):
    def test_readonly_uboot_allowlist_rejects_mutations(self):
        self.assertEqual(validate_readonly_command("version"), "version")
        self.assertEqual(validate_readonly_command("printenv bootcmd boot_targets"),
                         "printenv bootcmd boot_targets")
        for command in ("saveenv", "nand erase.chip", "nand write 0 0 0x1000",
                        "printenv", "version; reset", "mmc write 0 0 1"):
            with self.subTest(command=command), self.assertRaises(UartError):
                validate_readonly_command(command)

    def test_no_uboot_command_sent_without_verified_prompt(self):
        class SerialStub:
            def __init__(self): self.tx = bytearray()
            def write(self, data): self.tx.extend(data)
            def flush(self): pass
        console = UartConsole("/dev/null")
        console._serial = SerialStub()
        with self.assertRaisesRegex(UartError, "no verified U-Boot prompt"):
            console.command("version")
        self.assertEqual(console._serial.tx, b"")

    def test_prompt_unlocks_only_allowlisted_readonly_query(self):
        class SerialStub:
            def __init__(self):
                self.tx = []
                self.rx = [b"U-Boot 2022.01\r\nZynq> ", b"U-Boot 2022.01\r\nZynq> "]
            def write(self, data): self.tx.append(data)
            def flush(self): pass
            def read(self, size): return self.rx.pop(0) if self.rx else b""
        console = UartConsole("/dev/null", timeout=0.1)
        serial_stub = SerialStub()
        console._serial = serial_stub
        result = console.audit(("version",))
        self.assertEqual(serial_stub.tx, [b"\r", b"version\r"])
        self.assertIn("version", result)


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.profile = BoardProfile.load(PROFILE_PATH)
        self.image = self.root / "rootfs.ubi"
        self.image.write_bytes(synthetic_ubi())
        self.package = self.root / "package"
        create_package(self.profile, self.package, [f"rootfs.ubi={self.image}"])

    def tearDown(self):
        self.temp.cleanup()

    def test_package_integrity(self):
        self.assertEqual(len(verify_package(self.package, self.profile)["artifacts"]), 1)

    def test_tamper_detected(self):
        with (self.package / "rootfs.ubi").open("ab") as f:
            f.write(b"tamper")
        with self.assertRaises(ManifestError):
            verify_package(self.package, self.profile)

    def test_profile_mismatch_detected(self):
        data = json.loads(PROFILE_PATH.read_text())
        data["board"]["id"] = "other-board"
        other_file = self.root / "other.json"
        other_file.write_text(json.dumps(data))
        other = BoardProfile.load(other_file)
        with self.assertRaises(ManifestError):
            verify_package(self.package, other)

    def test_dry_run_plan_and_capacity_checks(self):
        plan = make_flash_plan(self.profile, self.package, "rootfs.ubi", "ubi", "mtd1:rootfs")
        self.assertFalse(plan.execution_enabled)
        self.assertEqual(plan.target_offset, 32 * 1024 * 1024)
        with self.assertRaises(FlashPlanError):
            make_flash_plan(self.profile, self.package, "rootfs.ubi", "ubi", "mtd0")

    def test_oversized_image_rejected(self):
        data = json.loads(PROFILE_PATH.read_text())
        data["storage"]["nand"]["partitions"]["ubi"]["size_bytes"] = 131072
        compact_profile_path = self.root / "compact-profile.json"
        compact_profile_path.write_text(json.dumps(data))
        compact_profile = BoardProfile.load(compact_profile_path)
        large = self.root / "large.bin"
        large.write_bytes(b"x" * 131073)
        package = self.root / "large-package"
        create_package(compact_profile, package, [f"large.bin={large}"])
        with self.assertRaises(FlashPlanError):
            make_flash_plan(compact_profile, package, "large.bin", "ubi", "mtd1:rootfs")

    def test_incompatible_ubi_geometry_rejected(self):
        image = self.root / "bad-geometry.ubi"
        image.write_bytes(synthetic_ubi(vid_offset=1024))
        package = self.root / "bad-geometry-package"
        create_package(self.profile, package, [f"bad.ubi={image}"])
        with self.assertRaisesRegex(FlashPlanError, "VID/data offsets"):
            make_flash_plan(self.profile, package, "bad.ubi", "ubi", "mtd1:rootfs")

    def test_apply_is_refused_without_touching_a_device(self):
        from zynqflash.cli import main
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            rc = main(["flash", "--package", str(self.package), "--component", "rootfs.ubi",
                       "--engine", "ubi", "--target", "mtd1:rootfs", "--apply"])
        self.assertEqual(rc, 2)
        self.assertIn("execution is intentionally disabled", error.getvalue())


class BackupTests(unittest.TestCase):
    def test_backup_instance_binding_and_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "src"
            source.mkdir()
            (source / "nand.raw-oob").write_bytes(b"immutable sample")
            # Source manifest format is compatible with sha256sum.
            import hashlib
            digest = hashlib.sha256((source / "nand.raw-oob").read_bytes()).hexdigest()
            (source / "SHA256SUMS").write_text(f"{digest}  nand.raw-oob\n")
            output = root / "backup"
            from zynqflash.cli import main
            rc = main(["backup", "--source-dir", str(source), "--board-id", "asset-001",
                       "--output", str(output)])
            self.assertEqual(rc, 0)
            self.assertEqual(verify_backup(output, "asset-001")["board_instance_id"], "asset-001")
            with self.assertRaises(ManifestError):
                verify_backup(output, "asset-002")
            (output / "nand.raw-oob").write_bytes(b"changed")
            with self.assertRaises(ManifestError):
                verify_backup(output)


if __name__ == "__main__":
    unittest.main()
