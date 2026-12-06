import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from zynqflash.builder import stage_v0911_receiver

SERVICE_DIR = Path(__file__).resolve().parents[1] / 'buildroot/external/package/sdrdma-safe'


class SDRStartupTests(unittest.TestCase):
    def test_installer_stages_current_startup_scripts_with_local_payload(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            init = root / 'etc/init.d'
            init.mkdir(parents=True)
            stage_v0911_receiver(root, b'local test payload')
            loader = init / 'S95sdr-fpga'
            self.assertEqual(loader.read_bytes(), (SERVICE_DIR / loader.name).read_bytes())
            self.assertTrue(loader.stat().st_mode & 0o111)
            self.assertTrue((init / 'S98websdr').stat().st_mode & 0o111)
            self.assertEqual((root / 'lib/firmware/zynqflash/eradiosdr-v0911.bin').read_bytes(),
                             b'local test payload')


    def test_fclk0_is_verified_before_firmware_and_failure_blocks_loading(self):
        for enable_works in (True, False):
            with self.subTest(enable_works=enable_works), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                (root / 'mounts').write_text('ubi0:rootfs / ubifs rw 0 0\n')
                (root / 'manager').mkdir()
                (root / 'manager/state').write_text('operating\n')
                (root / 'input/zynqflash').mkdir(parents=True)
                (root / 'input/zynqflash/eradiosdr-v0911.bin').touch()
                (root / 'gate').write_text('0x5\n')
                devmem = root / 'devmem'
                devmem.write_text('''#!/bin/sh
case "$1" in
    0xf8000178)
        [ ! -e "$ROOT/manager/firmware" ] || exit 17
        printf '%s\\n' "${3:-read}" >> "$ROOT/gate-log"
        if [ "$#" = 2 ]; then cat "$ROOT/gate"
        elif [ "$ENABLE_WORKS" = yes ]; then printf '%s\\n' "$3" > "$ROOT/gate"
        fi ;;
    0xf8008000|0xf8008014) printf '0x0\\n' ;;
    *) exit 18 ;;
esac
''')
                devmem.chmod(0o755)
                source = (SERVICE_DIR / 'S95sdr-fpga').read_text()
                for original, substitute in {
                    '/sys/class/fpga_manager/fpga0': root / 'manager',
                    '/run/zynqflash-sdr-fpga-ready': root / 'ready',
                    '/proc/mounts': root / 'mounts',
                    '/lib/firmware': root / 'input',
                    '/sys/bus/platform/devices/openzynqsdr/driver': root / 'unbound',
                }.items():
                    source = source.replace(original, str(substitute))
                env = dict(os.environ, ROOT=temp, PATH=temp + ':' + os.environ['PATH'],
                           ENABLE_WORKS='yes' if enable_works else 'no')
                result = subprocess.run(['sh', '-c', source, 'S95sdr-fpga', 'start'],
                                        env=env, capture_output=True)
                self.assertEqual(result.returncode, 0 if enable_works else 1)
                self.assertEqual((root / 'gate-log').read_text(), 'read\n4\nread\n')
                self.assertEqual((root / 'ready').exists(), enable_works)
                self.assertEqual((root / 'manager/firmware').exists(), enable_works)

    def test_restart_and_reload_propagate_start_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'modules').touch()
            loader = root / 'loader'
            loader.touch()
            loader.chmod(0o755)
            source = (SERVICE_DIR / 'S96sdrdma-safe').read_text()
            for original, substitute in {
                '/etc/init.d/S95sdr-fpga': loader,
                '/run/zynqflash-sdr-fpga-ready': root / 'fpga-ready',
                '/run/zynqflash-sdr-rx-ready': root / 'rx-ready',
                '/proc/modules': root / 'modules',
            }.items():
                source = source.replace(original, str(substitute))
            service = root / 'S96sdrdma-safe'
            service.write_text(source)
            service.chmod(0o755)
            for action in ('restart', 'reload'):
                with self.subTest(action=action):
                    result = subprocess.run([str(service), action], capture_output=True)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(b'fabric has not been loaded', result.stderr)
