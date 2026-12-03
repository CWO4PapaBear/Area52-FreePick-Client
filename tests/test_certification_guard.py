from pathlib import Path
import sys,unittest
sys.path.insert(0,str(Path(__file__).parents[1]/'tools/deployment'))
from certification_guard import validate_certifications

class CertificationGuardTests(unittest.TestCase):
    def setUp(self):
        self.config={'certification_additions':{'baseline':{'1':7},'allowed_entries':[2]}}
    def test_unchanged(self):validate_certifications(b'1\t7\n',self.config)
    def test_complete_unaffected_addition_during_countdown(self):validate_certifications(b'1\t7\n2\t7\n',self.config)
    def test_removal_change_conflict_partial_and_duplicate_rejected(self):
        for raw in [b'',b'1\t3\n',b'1\t7\n3\t7\n',b'1\t7\n2\t3\n',b'1\t7\n1\t7\n',b'invalid']:
            with self.subTest(raw=raw),self.assertRaises(RuntimeError):validate_certifications(raw,self.config)
