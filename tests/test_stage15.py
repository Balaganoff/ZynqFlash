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

class InstallerSupportTests(unittest.TestCase):
    def test_connection_index_is_private_and_keeps_only_paths(self):
        from zynqflash.access import remember,load
        from types import SimpleNamespace
        import os
        with tempfile.TemporaryDirectory() as directory:
            ssh=SimpleNamespace(host='192.0.2.1',known_hosts=Path(directory)/'hosts',identity=Path(directory)/'key')
            remember(directory,ssh,Path(directory)/'state')
            row=load(directory,'root@192.0.2.1')
            self.assertEqual(row['identity'],str(ssh.identity))
            self.assertEqual(os.stat(Path(directory)/'build/target-access.json').st_mode & 0o777,0o600)
            self.assertNotIn('password',row)

    def test_existing_ready_components_avoid_a_rebuild(self):
        from zynqflash.pipeline import build_custom
        def unpack(package,directory):
            (Path(directory)/'buildroot.config').write_text('BR2_PACKAGE_PYTHON3=y\n')
        with patch('zynqflash.pipeline.firmware.unpack',side_effect=unpack), \
             patch('zynqflash.pipeline.firmware.verify',return_value={}), \
             patch('zynqflash.pipeline.host_inputs') as host:
            result=build_custom('.',Mock(),'linux','ready.pkg',components='python')
            self.assertEqual(result,Path('ready.pkg'));host.assert_not_called()

    def test_reusable_tree_removes_owner_access_and_uses_pinned_defaults(self):
        import tarfile,io,json,hashlib
        from zynqflash.sanitize import clean,WEBSDR_ARCHIVE
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'tree'
            for name in ['root/.ssh/authorized_keys','etc/dropbear/host','var/lib/seedrng/seed.credit']:
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('owner-private-data')
            archive=Path(directory)/'upstream.tar.gz'
            payload=json.dumps({'admin_password':'example','user_password':'example','api_key':'example'}).encode()
            with tarfile.open(archive,'w:gz') as tar:
                member=tarfile.TarInfo(WEBSDR_ARCHIVE.removesuffix('-git4.tar.gz')+'/config/admin.json');member.size=len(payload);tar.addfile(member,io.BytesIO(payload))
            with patch('zynqflash.sanitize.WEBSDR_SHA256',hashlib.sha256(archive.read_bytes()).hexdigest()):
                admin=clean(root,sdr_source=archive)
            self.assertEqual(admin['admin_password'],'')
            self.assertEqual(admin['api_key'],'')
            self.assertEqual(list((root/'root/.ssh').iterdir()),[])
            self.assertFalse((root/'var/lib/seedrng').exists())
            self.assertIn('inet dhcp',(root/'etc/network/interfaces').read_text())

class ReadyCatalogTests(unittest.TestCase):
    def test_corrupt_part_refused_and_partial_cleaned(self):
        import hashlib,json
        from zynqflash.catalog import ready_package
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);payload=b'qualified-ready-kit';digest=hashlib.sha256(payload).hexdigest()
            part=root/'part';part.write_bytes(payload)
            catalog=root/'catalog.json'
            catalog.write_text(json.dumps({'firmware':[{'profile':'board','variant':'linux','sha256':digest,'size_bytes':len(payload),'parts':[{'file':'part','size_bytes':len(payload),'sha256':digest}]}]}))
            output=ready_package(root,'board','linux',catalog=catalog)
            self.assertEqual(output.read_bytes(),payload)
            output.unlink();part.write_bytes(b'x'*len(payload))
            with self.assertRaisesRegex(ValueError,'checksum mismatch'):
                ready_package(root,'board','linux',catalog=catalog)
            self.assertEqual(list((root/'build/firmware-cache').glob('*.partial')),[])

class LegacyFITTests(unittest.TestCase):
    @staticmethod
    def image():
        import struct,hashlib
        strings=b'data\0algo\0value\0'
        def word(n):return struct.pack('>I',n)
        def begin(name):
            b=name.encode()+b'\0'
            return word(1)+b+b'\0'*((-len(b))%4)
        def prop(name,data):
            return word(3)+word(len(data))+word(strings.index(name.encode()+b'\0'))+data+b'\0'*((-len(data))%4)
        tree=begin('')+begin('images')
        for name in ['k','f','r']:
            payload=(name*12).encode()
            tree+=begin(name)+prop('data',payload)+begin('hash')+prop('algo',b'sha256\0')+prop('value',hashlib.sha256(payload).digest())+word(2)+word(2)
        tree+=word(2)+word(2)+word(9)
        offset=56;stringsoffset=offset+len(tree);total=stringsoffset+len(strings)
        return struct.pack('>10I',0xd00dfeed,total,offset,stringsoffset,40,17,16,0,len(strings),len(tree))+bytes(16)+tree+strings

    def test_sha256_verified_before_legacy_conversion(self):
        from zynqflash.legacy_fit import compatible_fit
        data=self.image();result=compatible_fit(data)
        self.assertEqual(len(result),len(data))
        self.assertEqual(result.count(b'sha1\0'),3)
        for name in ['k','f','r']:
            self.assertEqual(data.index((name*12).encode()),result.index((name*12).encode()))
        damaged=bytearray(data);damaged[damaged.index(b'kkkkkkkkkkkk')]=ord('x')
        with self.assertRaisesRegex(ValueError,'SHA256 verification failed'):
            compatible_fit(damaged)

if __name__ == '__main__':
    unittest.main()
