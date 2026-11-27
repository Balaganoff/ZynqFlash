import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from zynqflash import sd_installer
from zynqflash.engines import nand


class CatalogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.media = Path(temp.name)
        self.catalog = self.media / "images/catalog.json"
        self.catalog.parent.mkdir()
        detector = patch.object(sd_installer.Installer, "detect_profile", return_value=sd_installer.BoardProfile.load(
            Path(sd_installer.__file__).with_name("data") / (sd_installer.BOARD + ".json")))
        inventory = patch.object(sd_installer, "inspect", return_value={})
        self.addCleanup(detector.stop)
        self.addCleanup(inventory.stop)
        detector.start()
        inventory.start()
        self.catalog.write_text(json.dumps({
            "format": "zynqflash-sd-catalog-v1",
            "board": sd_installer.BOARD,
            "boot_reference": {"size": 4096, "sha256": "0" * 64},
            "images": [{"id": "minimal", "name": "Minimal Linux", "description": "Linux",
                        "file": "minimal.pkg", "sha256": "1" * 64, "size": 10, "variant": "linux"}],
        }))

    def test_catalog_rejects_path_traversal(self):
        catalog = json.loads(self.catalog.read_text())
        catalog["images"][0]["file"] = "../minimal.pkg"
        self.catalog.write_text(json.dumps(catalog))
        with self.assertRaisesRegex(ValueError, "package name"):
            sd_installer.load_catalog(self.catalog.parent)

    def test_catalog_rejects_package_hash_mismatch_before_extraction(self):
        installer = sd_installer.Installer(self.media)
        (self.catalog.parent / "minimal.pkg").write_bytes(b"0123456789")
        with patch.object(sd_installer.firmware, "unpack") as unpack:
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                with sd_installer.verified_package(self.catalog.parent, installer.images["minimal"],
                                                    installer.profile, installer.boot, installer.scratch):
                    self.fail("corrupt package passed verification")
            unpack.assert_not_called()

    def test_destructive_actions_require_explicit_phrases_before_board_access(self):
        board = Mock()
        installer = sd_installer.Installer(self.media, board=board)
        for action, phrase in [("install", ""), ("reinitialize", "INSTALL"), ("restore", "INSTALL")]:
            with self.subTest(action=action):
                with self.assertRaisesRegex(ValueError, "Confirmation"):
                    installer.perform(action, "minimal", phrase)
        self.assertEqual(board.mock_calls, [])


class OfflineSafetyTests(unittest.TestCase):
    def test_detect_profile_requires_matching_ram_and_nand(self):
        for board_id in sd_installer.SUPPORTED_BOARDS:
            with self.subTest(board=board_id):
                profile = sd_installer.BoardProfile.load(
                    Path(sd_installer.__file__).with_name("data") / (board_id + ".json"))
                geometry = profile.nand["geometry"]
                ecc = profile.nand["ecc"]
                info = {
                    "compatible": profile.data["identification"]["compatible"][0],
                    "memtotal_kib": profile.data["memory"]["runtime_memtotal_kib_min"],
                    "mtd": [
                        {"name": name, "offset": part["offset_bytes"], "size": part["size_bytes"],
                         "erasesize": geometry["eraseblock_bytes"], "writesize": geometry["page_data_bytes"],
                         "oobsize": geometry["oob_bytes"], "ecc_strength": ecc["strength_bits"],
                         "ecc_step_size": ecc["step_bytes"], "ecc_failures": 0}
                        for name, part in profile.nand["partitions"].items() if name != "reserved-tail"
                    ],
                }
                self.assertEqual(sd_installer.Installer.detect_profile(info).board_id, board_id)
                info["memtotal_kib"] = 100000
                with self.assertRaisesRegex(ValueError, "Cannot uniquely identify"):
                    sd_installer.Installer.detect_profile(info)

    def test_refused_reformat_does_not_invoke_rollback(self):
        with tempfile.TemporaryDirectory() as path:
            package = Path(path)
            (package / "boot-image.bin").write_bytes(b"boot")
            for filename in ("rootfs.ubifs", "rootfs.ubi"):
                (package / filename).write_bytes(b"test")
            info = {"partition_layout": "current", "mtd": [
                {"device": "mtd0", "name": "boot-area", "ecc_failures": 0},
                {"device": "mtd1", "name": "rootfs-ubi", "ecc_failures": 0},
            ]}
            measured = {"boot-area": {"device": "mtd0"},
                        "rootfs-ubi": {"device": "mtd1", "flags": 0x400}}
            profile = Mock(board_id=sd_installer.BOARD)
            profile.nand = {"installation": {"root_partition": "rootfs-ubi", "slots": {},
                                              "boot_chain": {"capacity_bytes": 8192}},
                            "ubi_geometry_observed": {"vid_header_offset": 2048}}
            saved = {"whole_nand_covered": True, "inventory": info, "post_read_inventory": info,
                     "bad_block_maps": {"mtd1": {"bad_blocks": []}}}
            board = Mock()
            def execute(command, **kwargs):
                if command.startswith("nanddump"):
                    return hashlib.sha256(b"boot").hexdigest() + "  -\n"
                return ""
            board.run.side_effect = execute
            with patch.multiple(nand, check_images=Mock(), inspect=Mock(return_value=info),
                                qualify=Mock(return_value=measured), enter_ram=Mock(),
                                require_ram=Mock(return_value=info), restore=Mock()), \
                    patch.object(nand.firmware, "verify", return_value={"variant": "linux"}), \
                    patch.object(nand.backup, "acquire", return_value=saved), \
                    patch("zynqflash.storage.validate_live_mtd"):
                with self.assertRaisesRegex(nand.FlashError, "explicit reinitialization"):
                    nand.flash(board, profile, package, apply=True, backup_dir=package / "backup",
                               log=package / "journal", audit_tool="audit", allow_reformat=False, inherit_access=False)
                nand.restore.assert_not_called()
            calls = [call.args[0] for call in board.run.call_args_list]
            self.assertFalse(any(term in command for command in calls
                                 for term in ("ubiupdatevol", "ubiformat", "nandwrite", "flash_erase")))
