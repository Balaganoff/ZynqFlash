from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROFILECTL = ROOT / "buildroot/external/package/websdr/websdr-profile"
S98 = ROOT / "buildroot/external/package/websdr/S98websdr"
PROFILE_DIR = ROOT / "buildroot/external/board/websdr/overlay/etc/websdr/profiles.d"


class WebSDRProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.state = self.root / "active-profile"
        self.service_log = self.root / "service.log"
        fakebin = self.root / "bin"
        fakebin.mkdir()
        fake_id = fakebin / "id"
        fake_id.write_text("#!/bin/sh\necho 0\n")
        fake_id.chmod(0o755)
        self.fake_service = self.root / "S98websdr"
        self.fake_service.write_text(
            "#!/bin/sh\necho \"$1\" >>\"$SERVICE_LOG\"\n"
            "[ \"$1\" != start ] || [ ! -f \"$FAIL_START\" ]\n")
        self.fake_service.chmod(0o755)
        self.fake_led = self.root / "S97leds"
        self.fake_led.write_text("#!/bin/sh\nexit 0\n")
        self.fake_led.chmod(0o755)
        self.env = os.environ.copy()
        self.env.update({
            "PATH": str(fakebin) + os.pathsep + self.env.get("PATH", ""),
            "PROFILE_FILE": "unused",
            "WEBSDR_ACTIVE_PROFILE_FILE": str(self.state),
            "WEBSDR_PROFILE_DIR": str(PROFILE_DIR),
            "WEBSDR_SERVICE": str(self.fake_service),
            "WEBSDR_LED_SERVICE": str(self.fake_led),
            "SERVICE_LOG": str(self.service_log),
            "FAIL_START": str(self.root / "fail-start"),
        })

    def tearDown(self):
        self.temp.cleanup()

    def run_ctl(self, *args):
        return subprocess.run(["sh", str(PROFILECTL), *args], env=self.env,
                              text=True, capture_output=True, timeout=5)

    def test_diagnostic_and_sdr_switches(self):
        diag = self.run_ctl("select", "diagnostic")
        self.assertEqual(diag.returncode, 0, diag.stderr)
        self.assertEqual(self.state.read_text().strip(), "diagnostic")
        self.assertEqual(self.service_log.read_text().splitlines(), ["stop"])
        sdr = self.run_ctl("select", "sdr")
        self.assertEqual(sdr.returncode, 0, sdr.stderr)
        self.assertEqual(self.state.read_text().strip(), "sdr")
        self.assertEqual(self.service_log.read_text().splitlines(), ["stop", "start"])

    def test_unsupported_profiles_do_not_change_state(self):
        self.state.write_text("diagnostic\n")
        before = self.service_log.read_text() if self.service_log.exists() else ""
        for profile in ("analyzer", "transceiver", "home"):
            result = self.run_ctl("select", profile)
            self.assertEqual(result.returncode, 2)
            self.assertTrue(result.stderr.strip())
            self.assertEqual(self.state.read_text(), "diagnostic\n")
        after = self.service_log.read_text() if self.service_log.exists() else ""
        self.assertEqual(after, before)

    def test_failed_start_rolls_back_to_diagnostic(self):
        self.state.write_text("diagnostic\n")
        (self.root / "fail-start").touch()
        result = self.run_ctl("select", "sdr")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.state.read_text().strip(), "diagnostic")
        self.assertEqual(self.service_log.read_text().splitlines(), ["start", "stop"])

    def test_supervisor_honors_diagnostic_profile(self):
        log = self.root / "websdr.log"
        env = self.env.copy()
        env.update({
            "WEBSDR_RUN_DIR": str(self.root / "run"),
            "WEBSDR_LOG_FILE": str(log),
            "WEBSDR_ACTIVE_PROFILE_FILE": str(self.state),
            "WEBSDR_APP": str(self.root / "app-must-not-run"),
        })
        (self.root / "app-must-not-run").write_text("#!/bin/sh\nexit 99\n")
        (self.root / "app-must-not-run").chmod(0o755)
        self.state.write_text("diagnostic\n")
        result = subprocess.run(["sh", str(S98), "start"], env=env,
                                text=True, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("profile=diagnostic", log.read_text())
        self.assertFalse((self.root / "run/websdr-supervisor.pid").exists())

    def test_supervisor_refuses_unknown_profile(self):
        log = self.root / "websdr.log"
        env = self.env.copy()
        env.update({"WEBSDR_RUN_DIR": str(self.root / "run"),
                    "WEBSDR_LOG_FILE": str(log),
                    "WEBSDR_ACTIVE_PROFILE_FILE": str(self.state)})
        self.state.write_text("transceiver\n")
        result = subprocess.run(["sh", str(S98), "start"], env=env,
                                text=True, capture_output=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unsupported or invalid", log.read_text())


if __name__ == "__main__":
    unittest.main()
