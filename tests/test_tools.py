import importlib.util
import json
import os
from pathlib import Path
import pty
import subprocess
import tempfile
import time
import unittest

ROOT=Path(__file__).resolve().parents[1]

def load(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/'tools'/f'{name}.py')
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

class ToolsTest(unittest.TestCase):
    def test_physical_oob_and_bbt(self):
        m=load('nand_inspect')
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'dump.bin';data=bytearray(b'\xff'*(2112*64*2))
            data[2048]=0
            data[2112*64+2048+4:2112*64+2048+8]=b'Bbt0'
            p.write_bytes(data);r=m.inspect(p)
            self.assertEqual(r['bad_marker_candidates'][0]['block'],0)
            self.assertEqual(r['bbt_signature_candidates'][0]['block'],1)
            p.write_bytes(b'bad')
            with self.assertRaises(ValueError):m.inspect(p)

    def test_ubi_layout_header_and_volume_crc(self):
        m=load('nand_layout')
        import struct
        data=bytearray(b'\xff'*(2112*64))
        def put(offset,value):
            for idx,byte in enumerate(value):
                page,col=divmod(offset+idx,2048)
                data[page*2112+col]=byte
        ec=bytearray(64);ec[:4]=b'UBI#';ec[4]=1
        struct.pack_into('>II',ec,16,2048,4096)
        struct.pack_into('>I',ec,60,m.ubi_crc(ec[:60]));put(0,ec)
        vid=bytearray(64);vid[:4]=b'UBI!';vid[4]=1
        struct.pack_into('>II',vid,8,0x7fffefff,0)
        struct.pack_into('>I',vid,60,m.ubi_crc(vid[:60]));put(2048,vid)
        rec=bytearray(172);struct.pack_into('>IIIBBH',rec,0,1108,1,0,1,0,6)
        rec[16:22]=b'rootfs';struct.pack_into('>I',rec,168,m.ubi_crc(rec[:168]));put(4096,rec)
        r=m.analyze(data)
        self.assertTrue(r['ubi_blocks'][0]['ec_crc_valid'])
        self.assertTrue(r['ubi_blocks'][0]['vid_crc_valid'])
        self.assertEqual(r['volume_tables'][0]['records'][0]['name'],'rootfs')
        self.assertTrue(r['volume_tables'][0]['records'][0]['crc_valid'])
        data[16]^=1
        self.assertEqual(m.analyze(data)['summary']['invalid_ec_headers'],1)

    def test_uart_bidirectional_and_exclusive(self):
        master,slave=pty.openpty();port=os.ttyname(slave);os.close(slave)
        with tempfile.TemporaryDirectory() as td:
            log=Path(td)/'rx.bin'
            cmd=['python3',str(ROOT/'tools/uartctl.py'),'--port',port,'--log',str(log)]
            p=subprocess.Popen(cmd+['--read','2','--send','PING'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            try:
                # A PTY master is readable with EIO before the slave is opened.
                deadline=time.monotonic()+2
                events_file=log.with_suffix('.bin.events.jsonl')
                while not events_file.exists() and time.monotonic()<deadline and p.poll() is None:
                    time.sleep(.02)
                self.assertTrue(events_file.exists())
                import select
                self.assertTrue(select.select([master],[],[],2)[0])
                self.assertEqual(os.read(master,100),b'PING')
                busy=subprocess.run(cmd+['--read','0'],capture_output=True,timeout=2)
                self.assertNotEqual(busy.returncode,0)
                self.assertIn(b'locked',busy.stderr)
                os.write(master,b'REPLY\x00\n')
                out,err=p.communicate(timeout=4)
                self.assertEqual(p.returncode,0,err)
                self.assertEqual(log.read_bytes(),b'REPLY\x00\n')
                self.assertIn(b'REPLY\\x00',out)
                events=[json.loads(x) for x in log.with_suffix('.bin.events.jsonl').read_text().splitlines()]
                self.assertEqual([x['kind'] for x in events],['open','tx','rx','close'])
            finally:
                if p.poll() is None:p.kill();p.wait()
                p.stdout.close();p.stderr.close()
                os.close(master)

if __name__=='__main__':unittest.main()
