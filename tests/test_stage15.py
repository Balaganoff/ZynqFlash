import binascii
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
from zynqflash.configuration import select
from zynqflash.hardware.bootloader import packet, PROMPT

class Stage15Tests(unittest.TestCase):
    def test_original_prompt(self):
        for value in [b'\r\nzynq-uboot> ', b'\r\nZynq> ', b'\r\n=> ']:
            self.assertIsNotNone(PROMPT.search(value))
        self.assertIsNone(PROMPT.search(b'root@host:~# '))

    def test_ymodem_wire_packet(self):
        data = bytes(range(128))
        result = packet(1, 256, data)
        self.assertEqual(result[:3], bytes([1, 0, 255]))
        self.assertEqual(result[3:-2], data)
        self.assertEqual(int.from_bytes(result[-2:], 'big'), binascii.crc_hqx(data, 0))

    def test_config_selection_preserves_user_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)/'input'
            source.write_text('BR2_arm=y\n# BR2_PACKAGE_PYTHON3 is not set\nBR2_PACKAGE_DROPBEAR=y\n')
            output = select(source, Path(directory)/'saved', 'python,ssh,python')
            self.assertEqual(output.read_text().count('BR2_PACKAGE_PYTHON3=y'), 1)
            self.assertIn('BR2_arm=y', output.read_text())
            self.assertNotIn('PYTHON3 is not set', output.read_text())
            with self.assertRaisesRegex(ValueError, 'unknown components'):
                select(source, output, 'misspelled')

    def test_install_rejects_missing_component_before_hardware_access(self):
        from zynqflash.installer import install
        def unpack(package, directory):
            (Path(directory)/'buildroot.config').write_text('BR2_PACKAGE_DROPBEAR=y\n')
        with tempfile.TemporaryDirectory() as state, \
             patch('zynqflash.installer.firmware.unpack',side_effect=unpack), \
             patch('zynqflash.installer.firmware.verify',return_value={'variant':'linux'}), \
             patch('zynqflash.installer.inspect') as inspect:
            with self.assertRaisesRegex(ValueError,'lacks requested'):
                install(Mock(),Mock(),'input.pkg',variant='linux',state=state,components='python',apply=True)
            inspect.assert_not_called()

    def test_ram_inventory_rejects_wrong_bootloader_before_loading(self):
        from zynqflash.hardware.bootloader import Bootloader, BootstrapError
        boot=Bootloader.__new__(Bootloader)
        boot.settings={'factory_uboot':'2014.01-gfb1d3e7'}
        boot.command=Mock(return_value='U-Boot 2022.01')
        with self.assertRaisesRegex(BootstrapError,'unqualified U-Boot'):
            boot.inventory()
        boot.command.assert_called_once_with('version')

if __name__ == '__main__':
    unittest.main()
