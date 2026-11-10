import subprocess
import unittest
from pathlib import Path


class PersistentSSHKeyTests(unittest.TestCase):
    def test_authorized_keys_service_runs_after_data_before_dropbear(self):
        service = (
            Path(__file__).parents[1]
            / "buildroot/external/board/zynqflash/overlay/etc/init.d/S12ssh-authorized-keys"
        )
        self.assertTrue(service.is_file())
        self.assertTrue(service.stat().st_mode & 0o111)
        subprocess.run(["sh", "-n", str(service)], check=True)
        source = service.read_text()
        self.assertIn("/data/config/zynqflash/ssh/authorized_keys", source)
        self.assertIn('"/data"', source)
        self.assertIn("AUTH_DIR=/root/.ssh", source)
        self.assertIn("AUTHORIZED=$AUTH_DIR/authorized_keys", source)
        self.assertIn("persist_dropbear_keys", source)
        self.assertIn("DROPBEAR_DIR=/etc/dropbear", source)


if __name__ == "__main__":
    unittest.main()
