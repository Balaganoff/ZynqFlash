import copy
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zynqflash.cli import profile
from zynqflash.hardware.detect import qualify
from zynqflash.hardware.ssh import SSH,TransportError
from zynqflash.engines.nand import check_images,require_ram,FlashError,flash
from zynqflash.profile import ProfileError
from zynqflash.manifest import ManifestError,sha256_file
from zynqflash import firmware,backup
from test_zynqflash import synthetic_ubi

class Stage14Tests(unittest.TestCase):
    def setUp(self):
        self.p=profile('antminer-s9-xc7010-v1.3')
        g=self.p.nand['geometry']
        self.info={'compatible':'xlnx,zynq-7000','memtotal_kib':'492200','root_type':'tmpfs','ram_state':'ZYNQFLASH_RAM_READY','mtd':[]}
        for i,(name,m) in enumerate(self.p.nand['partitions'].items()):
            self.info['mtd'].append({'name':name,'device':'mtd'+str(i),'offset':m['offset_bytes'],'size':m['size_bytes'],'erasesize':g['eraseblock_bytes'],'writesize':g['page_data_bytes'],'oobsize':g['oob_bytes'],'ecc_strength':4,'ecc_step_size':512,'flags':0 if m['read_only'] else 1024,'ecc_failures':0})
    def package(self,root):
        d=Path(root)/'fw';d.mkdir()
        for name in ['rootfs.ubifs','zImage','system.dtb','boot-image.bin','buildroot.config','uImage']:(d/name).write_bytes(b'input')
        (d/'rootfs.ubi').write_bytes(synthetic_ubi())
        firmware.seal(d,self.p,'linux',{})
        return d
    def test_measured_geometry_and_memory_reject_wrong_profile(self):
        qualify(self.p,self.info)
        with self.assertRaisesRegex(ProfileError,'RAM'):qualify(profile('antminer-s9-xc7010-v1.2'),self.info)
        for field in ['size','offset','writesize','oobsize','ecc_strength','ecc_failures']:
            info=copy.deepcopy(self.info);info['mtd'][0][field]+=1
            with self.subTest(field=field),self.assertRaises(ProfileError):qualify(self.p,info)
    def test_v13_legacy_nand_map_is_accepted_only_as_declared_transition_source(self):
        legacy_name,parts=next(iter(self.p.nand['legacy_partitions'].items()))
        g=self.p.nand['geometry'];info=copy.deepcopy(self.info);info['mtd']=[]
        for index,(name,part) in enumerate(parts.items()):
            info['mtd'].append({'name':name,'device':'mtd'+str(index),'offset':part['offset_bytes'],'size':part['size_bytes'],'erasesize':g['eraseblock_bytes'],'writesize':g['page_data_bytes'],'oobsize':g['oob_bytes'],'ecc_strength':4,'ecc_step_size':512,'flags':0 if part['read_only'] else 1024,'ecc_failures':0})
        qualify(self.p,info)
        self.assertEqual(info['partition_layout'],legacy_name)
        info['mtd'][1]['size']-=g['eraseblock_bytes']
        with self.assertRaisesRegex(ProfileError,'supported board layout'):
            qualify(self.p,info)
    def test_direct_flash_refuses_to_erase_from_legacy_mtd_view(self):
        legacy_name,parts=next(iter(self.p.nand['legacy_partitions'].items()))
        g=self.p.nand['geometry'];info=copy.deepcopy(self.info);info['mtd']=[]
        for index,(name,part) in enumerate(parts.items()):
            info['mtd'].append({'name':name,'device':'mtd'+str(index),'offset':part['offset_bytes'],'size':part['size_bytes'],'erasesize':g['eraseblock_bytes'],'writesize':g['page_data_bytes'],'oobsize':g['oob_bytes'],'ecc_strength':4,'ecc_step_size':512,'flags':0 if part['read_only'] else 1024,'ecc_failures':0})
        with tempfile.TemporaryDirectory() as tmp:
            d=self.package(tmp)
            class FakeSSH:
                def run(self,script,**kwargs):return sha256_file(d/'boot-image.bin')
            with patch('zynqflash.engines.nand.inspect',return_value=info),patch('zynqflash.engines.nand.enter_ram') as ram,patch('zynqflash.engines.nand.backup.acquire') as acq:
                with self.assertRaisesRegex(FlashError,'qualified UART RAM bootstrap'):
                    flash(FakeSSH(),self.p,d,apply=True,backup_dir=Path(tmp)/'backup',log=Path(tmp)/'log')
                ram.assert_not_called();acq.assert_not_called()
    def test_reference_write_guard_checks_resolved_ip(self):
        with patch('socket.getaddrinfo',return_value=[(2,1,6,'',('192.168.1.53',0))]):
            with self.assertRaises(TransportError):SSH('reference-alias').guard_write()
    def test_package_hash_profile_and_archive_attacks(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=self.package(tmp);firmware.verify(d,self.p)
            with self.assertRaises(ManifestError):firmware.verify(d,profile('antminer-s9-xc7010-v1.2'))
            (d/'uImage').write_bytes(b'tampered')
            with self.assertRaises(ManifestError):firmware.verify(d,self.p)
            f=Path(tmp)/'evil.pkg'
            with tarfile.open(f,'w') as t:
                m=tarfile.TarInfo('../escape');m.size=3;t.addfile(m,io.BytesIO(b'bad'))
            with self.assertRaises(ManifestError):firmware.unpack(f,Path(tmp)/'extract')
    def test_root_ubi_oversize_and_bad_ec_header_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=self.package(tmp);check_images(self.p,d,{})
            (d/'rootfs.ubi').write_bytes(b'broken')
            with self.assertRaises(ValueError):check_images(self.p,d,{})
    def test_live_ubifs_refused_and_no_command_sent(self):
        class Fake:
            def run(self,*a,**k):raise AssertionError('must not mutate')
        with patch('zynqflash.engines.nand.inspect',return_value={**self.info,'root_type':'ubifs'}):
            with self.assertRaises(FlashError):require_ram(Fake())
    def test_wrong_hardware_fails_before_ram_or_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=self.package(tmp);bad={**self.info,'memtotal_kib':'1026248'}
            with patch('zynqflash.engines.nand.inspect',return_value=bad),patch('zynqflash.engines.nand.enter_ram') as ram,patch('zynqflash.engines.nand.backup.acquire') as acq:
                with self.assertRaises(ProfileError):flash(object(),self.p,d,apply=True,log=Path(tmp)/'log')
                ram.assert_not_called();acq.assert_not_called()
    def test_journal_accepts_backup_path_and_recovery_init_overrides_default(self):
        import gzip
        from zynqflash.engines.nand import journal
        from zynqflash.initramfs import create
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);tree=root/'tree';tree.mkdir()
            journal(root/'log','backup_verified',path='backup-directory')
            self.assertEqual(json.loads((root/'log').read_text())['path'],'backup-directory')
            create(tree,root/'a.gz',{'init':('file',0o755,b'#!/bin/sh\nexec /sbin/init\n')})
            create(tree,root/'b.gz',{'init':('file',0o755,b'#!/bin/sh\nexec /sbin/init\n')})
            self.assertEqual((root/'a.gz').read_bytes(),(root/'b.gz').read_bytes())
            content=gzip.decompress((root/'a.gz').read_bytes())
            self.assertIn(b'#!/bin/sh\nexec /sbin/init\n',content)
            self.assertIn(b'dev/console',content)

    def test_websocket_accept_is_checked_against_client_nonce(self):
        import base64,hashlib,socket,threading
        from zynqflash.verification import websocket,GUID
        for valid in [True,False]:
            with self.subTest(valid=valid),socket.socket() as listener:
                listener.bind(('127.0.0.1',0));listener.listen(1);listener.settimeout(2)
                port=listener.getsockname()[1]
                def serve():
                    conn,_=listener.accept()
                    with conn:
                        conn.settimeout(2);request=b''
                        while b'\r\n\r\n' not in request:request+=conn.recv(4096)
                        key=next(line.split(b':',1)[1].strip() for line in request.split(b'\r\n') if line.lower().startswith(b'sec-websocket-key:'))
                        accept=base64.b64encode(hashlib.sha1(key+GUID.encode()).digest()) if valid else b'wrong'
                        conn.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: '+accept+b'\r\n\r\n')
                        conn.recv(256)
                t=threading.Thread(target=serve,daemon=True);t.start()
                if valid:self.assertTrue(websocket('127.0.0.1',port,'/test')['accept_verified'])
                else:
                    with self.assertRaisesRegex(ValueError,'accept'):websocket('127.0.0.1',port,'/test')
                t.join(2);self.assertFalse(t.is_alive())

    def test_verify_diagnostic_checks_stopped_app_without_http_probe(self):
        import contextlib
        from zynqflash.cli import main
        info={**self.info,'root_type':'ubifs'}
        class FakeSSH:
            def run(self,script,**kwargs):
                if kwargs.get('mutate'):raise AssertionError('verify must be read-only')
                if 'installation.json' in script:return json.dumps({'profile':'antminer-s9-xc7010-v1.3','variant':'sdr'})
                if 'active-profile' in script:return 'diagnostic\n'
                return ''
        out=io.StringIO()
        with patch('zynqflash.cli.connect',return_value=FakeSSH()),patch('zynqflash.cli.inspect',return_value=info),patch('zynqflash.verification.web_services') as web,contextlib.redirect_stdout(out):
            self.assertEqual(main(['verify','--target','example.invalid','--profile',self.p.board_id]),0)
            web.assert_not_called()
        self.assertTrue(json.loads(out.getvalue())['diagnostic_websdr_stopped'])

    def test_profile_rejects_boot_chain_or_out_of_bounds_recovery_slot(self):
        from zynqflash.profile import BoardProfile
        for offset in [0,0x10000000]:
            with self.subTest(offset=offset),tempfile.TemporaryDirectory() as tmp:
                data=copy.deepcopy(self.p.data)
                data['storage']['nand']['installation']['slots']['kernel']['offset_bytes']=offset
                p=Path(tmp)/'profile.json';p.write_text(json.dumps(data))
                with self.assertRaises(ProfileError):BoardProfile.load(p)

    def test_oob_strip_is_bounded_and_preserves_main(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'dump').write_bytes(b'ABCDxxEFGHyy')
            row={'file':'dump','mtd':{'writesize':4,'oobsize':2,'size':8}}
            backup.main_area(root,row,root/'main');self.assertEqual((root/'main').read_bytes(),b'ABCDEFGH')
            backup.main_area(root,row,root/'slice',offset=4,length=3);self.assertEqual((root/'slice').read_bytes(),b'EFG')
            with self.assertRaises(ManifestError):backup.main_area(root,row,root/'bad',offset=4,length=5)

if __name__=='__main__':unittest.main()
