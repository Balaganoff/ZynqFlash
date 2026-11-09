import sys
from pathlib import Path
import unittest
import struct
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from nand_compare import compare
from nand_layout import ubi_crc
from nand_ubifs_crc import audit

class Stage2(unittest.TestCase):
    def test_diff_main_oob_addresses_and_direction(self):
        a=bytearray(b'\xff'*(2112*65));b=bytearray(a)
        a[2112*64+10]=0;b[2112*64+10]=4
        b[2048+3]=0xfe
        rows=compare(a,b)
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]['region'],'oob')
        self.assertEqual(rows[0]['column'],3)
        self.assertEqual(rows[0]['direction'],'1->0')
        self.assertEqual(rows[1]['main_byte_address'],64*2048+10)
        self.assertEqual(rows[1]['block'],1)
        self.assertEqual(rows[1]['direction'],'0->1')
        self.assertEqual(rows[1]['bit_count'],1)
        with self.assertRaises(ValueError):compare(a,b[:-1])

    def test_pl35x_single_bit_syndrome(self):
        from pl35x_model import ecc,recover
        data=bytes(range(256))*2
        stored=ecc(data).to_bytes(3,'little')
        self.assertEqual(recover(data,stored),(data,'clean'))
        for byte,bit in [(0,0),(0,7),(123,4),(511,7)]:
            bad=bytearray(data);bad[byte]^=1<<bit
            fixed,status=recover(bad,stored)
            self.assertEqual(status,'data_flip')
            self.assertEqual(fixed,data)

    def test_standalone_bbt_replay(self):
        from nand_bbt_stage2 import standalone_candidates,select_standalone,decode
        self.assertEqual(standalone_candidates(),[2047,2046,2044,2041])
        self.assertEqual(select_standalone({2046,2047}),2044)
        self.assertEqual(select_standalone({2046,2047},2044),2041)
        table=bytearray(b'\xff'*512);table[0]=0xfc|1
        self.assertEqual(decode(table,'standalone')[0]['meaning'],'reserved')
        self.assertEqual(decode(table,'linux_default')[0]['meaning'],'worn_bad')

    def test_archive_parser_and_symlink_root(self):
        from check_stage2_rootfs import cpio_entries,resolve
        import stat
        def entry(name,data,mode=stat.S_IFREG|0o755,ino=1):
            n=name.encode()+b'\0';v=[ino,mode,0,0,1,0,len(data),0,0,0,0,len(n),0]
            b=b'070701'+b''.join(f'{x:08x}'.encode() for x in v)+n
            b+=b'\0'*((-len(b))%4);b+=data;b+=b'\0'*((-len(data))%4)
            return b
        archive=entry('usr/bin/test',b'payload')+entry('bin',b'/usr/bin',stat.S_IFLNK|0o777,2)+entry('TRAILER!!!',b'',ino=3)
        e=cpio_entries(archive)
        self.assertEqual(resolve(e,'/bin/test')['data'],b'payload')
        with self.assertRaises(ValueError):cpio_entries(archive[:20])
        with self.assertRaises(ValueError):cpio_entries(b'bad!!!'+archive[6:])

    def test_ubifs_node_crc_detects_corruption(self):
        raw=bytearray(b'\xff'*(2112*64))
        def put(offset,value):
            for i,x in enumerate(value):
                page,col=divmod(offset+i,2048);raw[page*2112+col]=x
        ec=bytearray(64);ec[:4]=b'UBI#';struct.pack_into('>II',ec,16,2048,4096);put(0,ec)
        vid=bytearray(64);vid[:4]=b'UBI!';struct.pack_into('>II',vid,8,0,0);put(2048,vid)
        node=bytearray(32);node[:4]=b'\x31\x18\x10\x06';struct.pack_into('<I',node,16,len(node));node[20]=6
        struct.pack_into('<I',node,4,ubi_crc(node[8:]));put(4096,node)
        r=audit(raw);self.assertEqual(r['crc_valid_nodes'],1);self.assertEqual(r['crc_invalid_nodes'],0)
        raw[2*2112+28]^=1
        self.assertEqual(audit(raw)['crc_invalid_nodes'],1)

if __name__=='__main__':unittest.main()
