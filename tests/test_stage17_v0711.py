import hashlib
import tempfile
import unittest
from pathlib import Path

from zynqflash.platform.fpga import catalog, register_bitstream, validate_bitstream


class EradioV0711ProfileTests(unittest.TestCase):
    def test_v0711_candidate_is_fail_closed(self):
        profile = catalog()["profiles"]["eradiosdr-v0711-unqualified"]
        self.assertEqual(profile["state"], "analysis-only")
        self.assertEqual(profile["boards"], ["antminer-s9-xc7010-v1.3"])
        self.assertFalse(profile["manager_load_allowed"])

        with tempfile.TemporaryDirectory() as tmp:
            candidate = Path(tmp) / "candidate.bin"
            candidate.write_bytes(b"candidate FPGA image")
            record = register_bitstream(
                tmp,
                "eradiosdr-v0711-unqualified",
                "antminer-s9-xc7010-v1.3",
                candidate,
            )
            self.assertEqual(record["sha256"], hashlib.sha256(candidate.read_bytes()).hexdigest())
            self.assertFalse(record["load_allowed"])
            with self.assertRaisesRegex(ValueError, "not qualified"):
                validate_bitstream(record["profile"], record["board"], candidate, record)

    def test_v0711_overlay_adds_safe_reserved_memory_binding(self):
        overlay = Path(__file__).parents[1] / "fpga/profiles/eradiosdr-v0711-memory-region.dtso"
        source = overlay.read_text()
        self.assertIn('target-path = "/openzynqsdr"', source)
        self.assertIn("memory-region = <&reserved>", source)


if __name__ == "__main__":
    unittest.main()
