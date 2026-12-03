import base64
import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).parents[1]/'tools/deployment'))
from publication_common import GitHub

class ReadbackTests(unittest.TestCase):
    def record(self,data):
        return dict(sha=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest(),size=len(data),encoding='base64',content=base64.b64encode(data).decode())
    def test_small(self):
        r=self.record(b'small\r\n');api=GitHub();api.api=Mock(return_value=r)
        self.assertEqual(api.file('r','f'),(b'small\r\n',r['sha']))
    def test_large(self):
        data=b'x'*1682092;r=self.record(data);api=GitHub()
        api.api=Mock(side_effect=[dict(r,encoding='none',content=''),r])
        self.assertEqual(api.file('r','f')[0],data)
        self.assertEqual(api.api.call_args.args[0],'repos/r/git/blobs/'+r['sha'])
    def test_corruption(self):
        r=self.record(b'correct');r['content']=base64.b64encode(b'wrong').decode();api=GitHub();api.api=Mock(return_value=r)
        with self.assertRaises(RuntimeError):api.file('r','f')
    def test_missing(self):
        api=GitHub();api.api=Mock(return_value=None);self.assertEqual(api.file('r','f'),(None,None))
if __name__=='__main__':unittest.main()

class RecoveryTests(unittest.TestCase):
    def test_only_bridge_copy_changes(self):
        import tempfile, shutil
        import activate
        from unittest.mock import patch
        tools=Path(__file__).parents[1]/'tools/deployment'
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'publication').mkdir()
            original=root/'immutable-original.py';before=b'reviewed historical helper fixture'
            original.write_bytes(before)
            target=root/'publication/publication_common.py';target.write_bytes(before)
            current=(tools/'publication_common.py').read_bytes()
            actual_digest=activate.digest
            def fixture_digest(path):
                value=Path(path).read_bytes()
                if value==before:return '6877982d6d62b8e6b02684df20e893faf0d8c15862abbbb4d4eacb95967fe7f5'
                if Path(path)==tools/'publication_common.py':return 'ead9846fbfa819421c5827c80a8ceb8b6601dea4d298e0436b74ff22255433c3'
                return actual_digest(path)
            with patch.object(activate,'digest',side_effect=fixture_digest):
                activate.repair_publication_readback(root)
            self.assertEqual(target.read_bytes(),(tools/'publication_common.py').read_bytes())
            self.assertEqual(original.read_bytes(),before)
            target.write_bytes(b'unreviewed')
            activate.repair_publication_readback(root)
            self.assertEqual(target.read_bytes(),b'unreviewed')
