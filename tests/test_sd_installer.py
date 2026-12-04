import hashlib
from functools import partial
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from zynqflash import sd_installer
from zynqflash.engines import nand
from zynqflash.sd_language import preferred_language, translate


class LanguageTests(unittest.TestCase):
    def test_browser_priority_and_manual_override(self):
        self.assertEqual(preferred_language("", "fr, en-US;q=0.4, ru-RU;q=0.9"), "ru")
        self.assertEqual(preferred_language("zf_language=en", "ru-RU"), "en")
        self.assertEqual(preferred_language("", "fr, ru;q=0"), "en")
        self.assertEqual(translate("Проверяем SHA-256 пакета", "en"), "Checking the package SHA-256")


class LayoutSelectionTests(unittest.TestCase):
    def test_verified_ubifs_boot_requests_one_reboot(self):
        with tempfile.TemporaryDirectory() as work:
            media = Path(work)
            catalog = media / "images" / sd_installer.SUPPORTED_BOARDS[0] / "legacy-ubifs"
            catalog.mkdir(parents=True)
            fat = media / "fat"
            fat.mkdir()
            (fat / "installer-V1.2-UBIFS.itb").touch()
            profile = Mock(board_id=sd_installer.SUPPORTED_BOARDS[0],
                           data={"boot": {"kernel_format": "uImage"}})
            with (patch.object(sd_installer, "MEDIA", media),
                  patch.object(sd_installer, "SD_BOOT_MOUNT", fat),
                  patch.object(sd_installer.Installer, "detect_profile", return_value=profile),
                  patch.object(sd_installer, "inspect", return_value={}),
                  patch.object(sd_installer, "qualify", return_value={"boot-area": {"device": "mtd0"}}),
                  patch.object(sd_installer, "nand_readback", side_effect=[
                      nand.LEGACY_V12_CHAIN_SHA256, nand.LEGACY_V12_SCRIPT_SHA256,
                      nand.LEGACY_V12_CHAIN_SHA256, nand.LEGACY_V12_SCRIPT_SHA256]),
                  patch.object(sd_installer.subprocess, "run")):
                marker = fat / "ZFUBIFS.FLG"
                self.assertTrue(sd_installer.select_sd_layout())
                self.assertEqual(marker.read_bytes(), b"ZFBS")
                profile.data["boot"]["kernel_format"] = "zImage"
                self.assertFalse(sd_installer.select_sd_layout())
                self.assertFalse(marker.exists())


class ProgressTests(unittest.TestCase):
    def test_backup_counters_and_independent_overall_progress(self):
        rows = [{"event": "checking_board"}]
        previous = 0
        for stage in ("backup_reading", "backup_checking"):
            for count in (0, 25, 100):
                rows.append(dict(event=stage, processed_bytes=count, total_bytes=100))
                result = sd_installer.measured_progress("backup", rows, "running")
                self.assertEqual(result["stage_percent"], count)
                self.assertGreaterEqual(result["overall_percent"], previous)
                self.assertLess(result["overall_percent"], 100)
                previous = result["overall_percent"]
        self.assertEqual(sd_installer.measured_progress("backup", rows, "done")["overall_percent"], 100)

    def test_rollback_does_not_rewind_install_progress(self):
        rows = [{"event": "finalizing_installation"},
                {"event": "backup_checking", "processed_bytes": 1, "total_bytes": 10},
                {"event": "rollback_failed"}]
        progress = sd_installer.measured_progress("reinitialize", rows, "error")
        self.assertIsNone(progress["stage_percent"])
        self.assertEqual(progress["overall_percent"], 90)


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
            "images": [{"id": "developer", "name": "Linux + Developer", "description": "Linux",
                        "file": "developer.pkg", "sha256": "1" * 64, "size": 10, "variant": "linux"}],
        }))

    def test_catalog_rejects_path_traversal(self):
        catalog = json.loads(self.catalog.read_text())
        catalog["images"][0]["file"] = "../developer.pkg"
        self.catalog.write_text(json.dumps(catalog))
        with self.assertRaisesRegex(ValueError, "package name"):
            sd_installer.load_catalog(self.catalog.parent)

    def test_catalog_rejects_package_hash_mismatch_before_extraction(self):
        installer = sd_installer.Installer(self.media)
        (self.catalog.parent / "developer.pkg").write_bytes(b"0123456789")
        with patch.object(sd_installer.firmware, "unpack") as unpack:
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                with sd_installer.verified_package(self.catalog.parent, installer.images["developer"],
                                                    installer.profile, installer.boot, installer.scratch):
                    self.fail("corrupt package passed verification")
            unpack.assert_not_called()

    def test_destructive_actions_require_explicit_phrases_before_board_access(self):
        board = Mock()
        installer = sd_installer.Installer(self.media, board=board)
        for action, phrase in [("install", ""), ("reinitialize", "INSTALL"), ("restore", "INSTALL")]:
            with self.subTest(action=action):
                with self.assertRaisesRegex(ValueError, "Confirmation"):
                    installer.perform(action, "developer", phrase)
        self.assertEqual(board.mock_calls, [])

    def test_sd_verification_allows_unknown_boot_chain_in_engine(self):
        installer = sd_installer.Installer(self.media, board=Mock())
        with (patch.object(installer, "check_board") as check,
              patch.object(sd_installer, "verified_package") as package,
              patch.object(sd_installer, "flash") as flash):
            package.return_value.__enter__.return_value = (self.media, {})
            result = installer.perform("verify", "developer")
        check.assert_called_once_with()
        self.assertTrue(flash.call_args.kwargs["allow_unknown_boot_chain"])
        self.assertFalse(flash.call_args.kwargs["apply"])
        self.assertNotIn("boot compatibility verified", result)

    def test_web_rejects_get_cross_origin_and_post_replay(self):
        installer = sd_installer.Installer(self.media, board=Mock())
        installer.board.run.return_value = ""
        entered = threading.Event()
        release = threading.Event()

        def perform(*args):
            entered.set()
            self.assertTrue(release.wait(5))
            return "Done"

        installer.perform = Mock(side_effect=perform)
        handler = partial(sd_installer.WebHandler, installer=installer)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                body = f"action=reinitialize&selection=developer&confirmation=yes&revision={installer.form_revision}"
                headers = {"Host": "127.0.0.1", "Origin": "http://127.0.0.1",
                           "Content-Type": "application/x-www-form-urlencoded"}

                def request(method, request_headers):
                    with self.subTest(method=method, origin=request_headers["Origin"]):
                        conn = HTTPConnection(*server.server_address)
                        try:
                            conn.request(method, "/operation", body=body, headers=request_headers)
                            response = conn.getresponse()
                            response.read()
                            return response.status
                        finally:
                            conn.close()

                self.assertEqual(request("GET", headers), 404)
                self.assertEqual(request("POST", {**headers, "Origin": "http://external.test"}), 403)
                installer.perform.assert_not_called()
                self.assertEqual(request("POST", headers), 202)
                self.assertTrue(entered.wait(2))
                self.assertFalse(release.is_set())
                self.assertEqual(request("POST", headers), 409)
                installer.perform.assert_called_once_with("reinitialize", "developer", "ERASE DATA")
                conn = HTTPConnection(*server.server_address)
                try:
                    conn.request("GET", "/api/status")
                    response = conn.getresponse()
                    self.assertEqual(json.load(response)["state"], "running")
                finally:
                    conn.close()
            finally:
                release.set()
                server.shutdown()
                worker.join()


class OfflineSafetyTests(unittest.TestCase):
    def test_unknown_boot_chain_is_logged_and_preserved_for_sd(self):
        for board_id in sd_installer.SUPPORTED_BOARDS:
            profile = sd_installer.BoardProfile.load(
                Path(sd_installer.__file__).with_name("data") / (board_id + ".json"))
            reference = {"size": 4096, "sha256": "0" * 64}
            board = Mock()
            with (self.subTest(board=board_id), tempfile.TemporaryDirectory() as work,
                  patch.object(nand, "nand_readback", return_value="1" * 64)):
                log = Path(work) / "transaction.jsonl"
                result = nand.qualify_boot_chain(board, profile, "mtd0", reference,
                                                 allow_unknown=True, log=log)
                self.assertEqual(result, "unknown-preserved")
                event = json.loads(log.read_text())
                self.assertEqual(event["event"], "unknown_boot_chain_preserved")
                self.assertEqual(event["sha256"], "1" * 64)
                self.assertFalse(event["nand_boot_verified"])
                board.assert_not_called()
                self.assertEqual(board.mock_calls, [])

    def test_sd_unknown_chain_policy_does_not_ignore_read_errors_or_bounds(self):
        profile = sd_installer.BoardProfile.load(
            Path(sd_installer.__file__).with_name("data") / (sd_installer.BOARD + ".json"))
        reference = {"size": 4096, "sha256": "0" * 64}
        with patch.object(nand, "nand_readback", side_effect=nand.FlashError("read failed")):
            with self.assertRaisesRegex(nand.FlashError, "read failed"):
                nand.qualify_boot_chain(Mock(), profile, "mtd0", reference, allow_unknown=True)
        reference["size"] = profile.nand["installation"]["boot_chain"]["capacity_bytes"] + 1
        with patch.object(nand, "nand_readback") as read:
            with self.assertRaisesRegex(nand.FlashError, "exceeds preserved chain"):
                nand.qualify_boot_chain(Mock(), profile, "mtd0", reference, allow_unknown=True)
            read.assert_not_called()

    def test_corrected_ecc_details_are_logged_without_changing_command_output(self):
        board = sd_installer.LocalBoard()
        with tempfile.TemporaryDirectory() as work:
            board.diagnostics = Path(work) / "commands.stderr.log"
            result = Mock(returncode=0, stdout="checksum", stderr="ECC: 1 corrected bitflip")
            with patch.object(sd_installer.subprocess, "run", return_value=result):
                self.assertEqual(board.run("nanddump"), "checksum")
            self.assertIn(result.stderr, board.diagnostics.read_text(encoding="utf-8"))
        row = {"event": "nand_health_checked", "corrected_bits": {"mtd0": 1, "mtd1": 2}, "ecc_failures": 0}
        self.assertIn("ECC: 3", sd_installer.event_label(row))

    def test_stock_v13_boot_chain_requires_known_digest_and_fixed_slots(self):
        profile = sd_installer.BoardProfile.load(
            Path(sd_installer.__file__).with_name("data") / (sd_installer.BOARD + ".json"))
        reference = {"size": 2559872, "sha256": "0" * 64}
        stock = "838294ad3c7a541d3855835f67c5ad891ee127690fcfb20b1345f9add3787086"
        with patch.object(nand, "nand_readback", side_effect=["1" * 64, stock]) as readback:
            self.assertEqual(nand.qualify_boot_chain(Mock(), profile, "mtd0", reference),
                             "v1.3-stock-2018-fixed-slots")
            self.assertEqual(readback.call_args.args[1:], ("mtd0", 0, 0x400000))
        with patch.object(nand, "nand_readback", return_value="1" * 64):
            with self.assertRaises(nand.FlashError):
                nand.qualify_boot_chain(Mock(), profile, "mtd0", reference)
        profile.nand["installation"]["slots"]["dtb"]["offset_bytes"] += 0x20000
        with patch.object(nand, "nand_readback", side_effect=["1" * 64, stock]) as readback:
            with self.assertRaises(nand.FlashError):
                nand.qualify_boot_chain(Mock(), profile, "mtd0", reference)
            self.assertEqual(readback.call_count, 1)

    def test_legacy_v12_boot_chain_requires_known_digest_and_preserved_script(self):
        profile = sd_installer.BoardProfile.load(
            Path(sd_installer.__file__).with_name('data') / 'antminer-s9-xc7010-v1.2.json')
        reference = {'size': 0x400000, 'sha256': '0' * 64}
        legacy = 'e7ddbc312be323e632b068c2e03ff909abf0c22907fa7e62cd6c994e80c4079c'
        with patch.object(nand, 'nand_readback', return_value=legacy):
            self.assertEqual(nand.qualify_boot_chain(Mock(), profile, 'mtd0', reference),
                             'v1.2-legacy-sdr-ubifs-script')
            profile.nand['installation']['slots']['boot-script']['preserve_existing'] = False
            with self.assertRaises(nand.FlashError):
                nand.qualify_boot_chain(Mock(), profile, 'mtd0', reference)
        with patch.object(nand, 'nand_readback', return_value='1' * 64):
            with self.assertRaises(nand.FlashError):
                nand.qualify_boot_chain(Mock(), profile, 'mtd0', reference)

    def test_slot_readback_checks_nanddump_exit_and_excludes_padding(self):
        board = Mock()
        def execute(command, **kwargs):
            return subprocess.run(
                ["bash", "-c", f"nanddump() {{ printf abcPAD; return {code}; }}; {command}"],
                check=True, text=True, capture_output=True,
            ).stdout
        board.run.side_effect = execute
        code = 0
        self.assertEqual(nand.nand_readback(board, "mtd0", 0, 3), hashlib.sha256(b"abc").hexdigest())
        code = 1
        with self.assertRaises(subprocess.CalledProcessError):
            nand.nand_readback(board, "mtd0", 0, 3)

    def test_board_command_failure_includes_command_and_diagnostics(self):
        board = sd_installer.LocalBoard()
        result = Mock(returncode=1, stderr="ubidetach: resource busy", stdout="mount list")
        with patch.object(sd_installer.subprocess, "run", return_value=result):
            with self.assertRaises(RuntimeError) as error:
                board.run("ubidetach /dev/ubi_ctrl -d 0")
        message = str(error.exception)
        for field in ("1", "ubidetach /dev/ubi_ctrl -d 0", "resource busy", "mount list"):
            self.assertIn(field, message)

    def test_ipv4_address_omits_interface_and_prefix(self):
        board = Mock()
        board.run.return_value = "2: eth0    inet 192.168.2.25/24 scope global eth0\n"
        self.assertEqual(sd_installer.ipv4_address(board), "192.168.2.25")
        board.run.return_value = ""
        self.assertEqual(sd_installer.ipv4_address(board), "")

    def test_detect_profile_requires_matching_ram_and_nand(self):
        v12, v13 = (sd_installer.BoardProfile.load(
            Path(sd_installer.__file__).with_name("data") / (board_id + ".json"))
            for board_id in sd_installer.SUPPORTED_BOARDS)
        for profile in (v12, sd_installer.v12_factory_profile(v12, v13), v13):
            with self.subTest(board=profile.board_id, boot=profile.data["boot"]["kernel_format"]):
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
                self.assertEqual(sd_installer.Installer.detect_profile(info).data, profile.data)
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
                                              "boot_chain": {"offset_bytes": 0, "capacity_bytes": 8192}},
                            "ubi_geometry_observed": {"vid_header_offset": 2048}}
            saved = {"whole_nand_covered": True, "inventory": info, "post_read_inventory": info,
                     "bad_block_maps": {"mtd1": {"bad_blocks": []}}}
            board = Mock()
            def execute(command, **kwargs):
                if "nanddump -q" in command:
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
