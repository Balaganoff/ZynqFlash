import hashlib
import json
import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "hardware-services"))

from zynqflash.platform.configure import configure
from zynqflash.platform.fpga import register_bitstream, validate_bitstream
from zynqflash.platform.inventory import inventory
from zynqflash.platform.registry import resolve_features, validate_resources
from zynqflash.platform.transceiver import TransceiverController
from zynqflash.profile import BoardProfile
from zynqflash.firmware import _legacy_profile_matches
from zynqflash.storage import apply_profile_partitions, make_layout, parse_data_size, validate_dtb_partitions
from zynqplatform.events import record_event
from zynqflash.cli import main as cli_main


class RegistryTests(unittest.TestCase):
    def test_feature_dependencies_are_resolved(self):
        self.assertEqual(resolve_features(["oled-ssd1306"]), ["i2c", "oled-ssd1306"])
        self.assertIn("gpio", resolve_features(["encoder"]))

    def test_unknown_feature_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown platform feature"):
            resolve_features(["arbitrary-mio-toggle"])

    def test_hdmi_hatboard_pin_conflict_reported_on_v13(self):
        report = validate_resources("antminer-s9-xc7010-v1.3", ["hdmi-hatboard"])
        self.assertFalse(report["safe_for_pinmux_generation"])
        self.assertEqual({x["resource"] for x in report["conflicts"]}, {"MIO37", "MIO38"})

    def test_i2c_route_remains_unresolved_for_both_revisions(self):
        for board in ("antminer-s9-xc7010-v1.2", "antminer-s9-xc7010-v1.3"):
            report = validate_resources(board, ["oled-ssd1306"])
            self.assertTrue(report["unresolved_routes"])
            self.assertFalse(report["safe_for_pinmux_generation"])


class StorageLayoutTests(unittest.TestCase):
    def setUp(self):
        self.v13 = BoardProfile.load(ROOT / "zynqflash/data/antminer-s9-xc7010-v1.3.json")
        self.v12 = BoardProfile.load(ROOT / "zynqflash/data/antminer-s9-xc7010-v1.2.json")

    def test_v13_data_size_is_eraseblock_aligned_with_reserves(self):
        layout = make_layout(self.v13, "48M", 46_346_240)
        self.assertEqual(layout["data_volume"]["name"], "data")
        self.assertGreaterEqual(layout["rootfs_update_headroom_percent"], 30)
        self.assertGreater(layout["unallocated_lebs"], 0)
        self.assertEqual(layout["data_volume"]["volume_bytes"] % layout["leb_bytes"], 0)
        self.assertEqual(layout["partition_pebs"], 1776)
        self.assertGreaterEqual(layout["data_volume"]["estimated_user_bytes"], layout["data_volume"]["requested_bytes"])

    def test_auto_and_no_data_are_distinct(self):
        auto = make_layout(self.v13, "auto", 46_346_240)
        none = make_layout(self.v13, "none", 46_346_240)
        self.assertIsNotNone(auto["data_volume"])
        self.assertIsNone(none["data_volume"])
        self.assertEqual(parse_data_size("48M"), 48 * 1024 * 1024)

    def test_v12_layout_uses_its_own_nand_partition(self):
        layout = make_layout(self.v12, "48M", 46_346_240)
        self.assertEqual(layout["nand_partition"], "ubi")
        self.assertEqual(layout["partition_pebs"], 1785)
        self.assertNotEqual(layout["mtd_size_bytes"], make_layout(self.v13, "48M", 46_346_240)["mtd_size_bytes"])

    def test_stage15_profile_may_omit_only_stage16_storage_planning_fields(self):
        old=json.loads(json.dumps(self.v13.data))
        for key in ("ubi_bad_peb_reserve","ubi_bad_peb_reserve_evidence","ubi_layout_pebs"):
            old["storage"]["nand"]["installation"].pop(key)
        self.assertTrue(_legacy_profile_matches(old,self.v13.data))
        old["storage"]["nand"]["geometry"]["eraseblock_bytes"] += 1
        self.assertFalse(_legacy_profile_matches(old,self.v13.data))

    @unittest.skipUnless(shutil.which("dtc") and shutil.which("fdtput") and shutil.which("fdtget"),
                         "requires device-tree compiler tools")
    def test_v13_legacy_dtb_is_transformed_to_expanded_profile_map(self):
        legacy = self.v13.nand["legacy_partitions"]["v13-legacy-144m-root-plus-78m-reserve"]
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "legacy.dts"
            candidate = Path(tmp) / "system.dtb"
            nodes = []
            for name, part in legacy.items():
                offset, size = part["offset_bytes"], part["size_bytes"]
                nodes.append(f'partition@{offset:x} {{ label = "{name}"; reg = <{offset:#x} {size:#x}>; }};')
            source.write_text('/dts-v1/; / { partitions { compatible = "fixed-partitions"; '
                              '#address-cells = <1>; #size-cells = <1>; ' + ' '.join(nodes) + ' }; };')
            subprocess.run(["dtc", "-I", "dts", "-O", "dtb", "-o", str(candidate), str(source)], check=True)
            apply_profile_partitions(self.v13,candidate)
            labels=validate_dtb_partitions(self.v13,candidate)
            self.assertEqual(labels["rootfs-ubi"],(33_554_432,232_783_872))
            self.assertNotIn("upgrade-reserved",labels)

    def test_event_journal_is_bounded_and_rotates(self):
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(8):record_event('test',{'n':i},directory=tmp,max_bytes=180,archives=2)
            files=list(Path(tmp).glob('events*.jsonl'))
            self.assertLessEqual(len(files),3)
            self.assertTrue(any(p.name=='events.1.jsonl' for p in files))


class ConfigurationTests(unittest.TestCase):
    def test_buildroot_config_overlay_and_safe_policy_generated(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = configure(ROOT, "antminer-s9-xc7010-v1.3", "linux",
                               "i2c,spi,gpio,oled-ssd1306,mqtt", Path(tmp) / "config")
            out = Path(tmp) / "config"
            config = (out / "buildroot.config").read_text()
            policy = json.loads((out / "rootfs-overlay/etc/zynqplatform/hardware-policy.json").read_text())
            self.assertIn("BR2_PACKAGE_ZYNQPLATFORM=y", config)
            self.assertIn("BR2_PACKAGE_PYTHON3=y", config)
            self.assertIn("BR2_ROOTFS_OVERLAY=", config)
            self.assertEqual(policy["default_physical_io"], "disabled")
            self.assertEqual(policy["gpio"], {})
            self.assertEqual(result["device_tree_fragment"], "system.dts.fragment")
            self.assertFalse(result["resource_validation"]["safe_for_pinmux_generation"])

    def test_conflicting_hdmi_selection_fails_before_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "bad"
            with self.assertRaisesRegex(ValueError, "resource conflict"):
                configure(ROOT, "antminer-s9-xc7010-v1.3", "sdr", "hdmi-hatboard", output)
            self.assertFalse(output.exists())

    def test_transceiver_feature_keeps_tx_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = configure(ROOT, "antminer-s9-xc7010-v1.3", "sdr", "transceiver-shell", Path(tmp) / "cfg")
            config = (Path(tmp) / "cfg/buildroot.config").read_text()
            service = result["service_config"]
            self.assertIn("BR2_PACKAGE_ZYNQPLATFORM=y", config)
            self.assertFalse(service["tx_enabled"])


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "hardware-services"))
        from zynqplatform.backends import MockBackend, LinuxBackend
        from zynqplatform.devices import OLED128x64, BME280, HD44780I2C, RotaryEncoder
        cls.MockBackend, cls.LinuxBackend = MockBackend, LinuxBackend
        cls.OLED128x64, cls.BME280, cls.HD44780I2C, cls.RotaryEncoder = OLED128x64, BME280, HD44780I2C, RotaryEncoder

    def test_mock_gpio_i2c_spi_uart_interfaces(self):
        mock = self.MockBackend()
        mock.gpio_write("gpiochip0", 99, 1)
        self.assertEqual(mock.gpio_read("gpiochip0", 99), 1)
        mock.i2c_write(0, 0x76, b"\xd0\x60")
        self.assertEqual(mock.i2c_read(0, 0x76, 0xD0, 1), b"\x60")
        self.assertEqual(mock.spi_transfer("/dev/spidev0.0", b"\x12"), b"\x12")
        mock.serial_write("/dev/ttyPS1", 115200, b"test")
        self.assertEqual(mock.uart[-1][2], b"test")

    def test_linux_backend_denies_unknown_gpio_without_opening_device(self):
        backend = self.LinuxBackend({"gpio": {}, "i2c": {}, "spi": {}, "uart": {}})
        with self.assertRaisesRegex(PermissionError, "not electrically qualified"):
            backend.gpio_write("/dev/gpiochip0", 15, 1)

    def test_oled_mock_framebuffer(self):
        mock = self.MockBackend()
        display = self.OLED128x64(mock, controller="sh1106")
        self.assertTrue(display.initialize()["simulated"])
        display.set_pixel(127, 63)
        self.assertEqual(display.buffer[-1], 0x80)
        result = display.flush()
        self.assertEqual(result["bytes_written"], 1024)
        self.assertEqual(len(mock.i2c), 2)

    def test_bme280_identity_and_raw_register_sample(self):
        mock = self.MockBackend()
        mock.i2c[(0, 0x76, b"\xd0")] = b"\x60"
        mock.i2c[(0, 0x76, b"\xf7")] = bytes.fromhex("655ac07e ed00ab12".replace(" ", ""))
        device = self.BME280(mock)
        self.assertEqual(device.identify()["device"], "BME280")
        sample = device.raw_sample()
        self.assertIn("temperature_raw", sample)
        self.assertIn("raw ADC", sample["units"])

    def test_lcd_requires_explicit_unique_backpack_mapping(self):
        mapping = {"rs": 0, "enable": 2, "backlight": 3, "d4": 4, "d5": 5, "d6": 6, "d7": 7}
        driver = self.HD44780I2C(self.MockBackend(), 0, 0x27, mapping)
        driver.write_byte(0x41, data=True)
        self.assertTrue(driver.backend.i2c)
        mapping["d7"] = mapping["d6"]
        with self.assertRaisesRegex(ValueError, "unique"):
            self.HD44780I2C(self.MockBackend(), 0, 0x27, mapping)

    def test_encoder_quadrature_and_inventory(self):
        encoder = self.RotaryEncoder()
        for a, b in [(0, 1), (1, 1), (1, 0), (0, 0)]:
            position = encoder.update(a, b)
        self.assertEqual(position, 4)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root / "dev").mkdir(); (root / "dev/gpiochip0").touch()
            status = inventory(root)
            self.assertTrue(status["interfaces"][0]["detected"])
            self.assertTrue(status["does_not_probe_i2c_addresses"])

    def test_cli_mock_actions_and_physical_guard(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(cli_main(["hardware", "--mock", "--gpio-write", "4=1"]), 0)
        self.assertIn('"simulated": true', out.getvalue())
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(cli_main(["hardware", "--gpio-write", "15=1"]), 2)
        self.assertIn("not electrically qualified", err.getvalue())

    def test_cli_help_and_radio_tx_denial(self):
        for command in ["configure", "hardware", "fpga", "radio", "storage"]:
            with contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as result:
                    cli_main([command, "--help"])
            self.assertEqual(result.exception.code, 0)
        radio = TransceiverController()
        with self.assertRaisesRegex(RuntimeError, "TX is disabled"):
            radio.request_tx(True)
        self.assertFalse(radio.state.ptt)
        self.assertFalse(radio.state.tx_enabled)
        self.assertFalse(radio.backend.ptt_state)


class FPGATests(unittest.TestCase):
    def test_register_hash_without_loading_and_refuse_unqualified_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            bit = Path(tmp) / "candidate.bit"; bit.write_bytes(b"simulation-only")
            record = register_bitstream(tmp, "hdmi-hatboard-not-qualified", "antminer-s9-xc7010-v1.3", bit)
            self.assertEqual(record["sha256"], hashlib.sha256(b"simulation-only").hexdigest())
            self.assertFalse(record["load_allowed"])
            with self.assertRaisesRegex(ValueError, "not qualified"):
                validate_bitstream(record["profile"], record["board"], bit, record)

    def test_tampered_bitstream_fails_hash_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            bit = Path(tmp) / "candidate.bit"; bit.write_bytes(b"original")
            record = register_bitstream(tmp, "hdmi-hatboard-not-qualified", "antminer-s9-xc7010-v1.3", bit)
            bit.write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "SHA256"):
                validate_bitstream(record["profile"], record["board"], bit, record)


if __name__ == "__main__":
    unittest.main()
