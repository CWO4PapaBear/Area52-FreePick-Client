from pathlib import Path
import importlib.util,unittest
from unittest.mock import patch
T=Path(__file__).resolve().parents[1]/'tools/deployment'
spec=importlib.util.spec_from_file_location('cloud_wallet_candidate',T/'cloud_activation.py')
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
class WalletCloudTests(unittest.TestCase):
    def test_no_wallet_no_query(self):
        with patch.object(c,'sql') as sql:c.check_wallet_rollback({});sql.assert_not_called()
    def test_empty_wallet_and_missing_schema(self):
        for responses in ([b'0'],[b'1',b'0']):
            with patch.object(c,'sql',side_effect=responses):c.check_wallet_rollback({'account_wallet_rollback_guard':True})
    def test_used_incomplete_and_unreadable_fail_closed(self):
        for responses in ([b'1',b'1'],[b'2'],[b'bad']):
            with patch.object(c,'sql',side_effect=responses),self.assertRaises(RuntimeError):c.check_wallet_rollback({'account_wallet_rollback_guard':True})
    def test_runtime_guard(self):
        for marker in (b'account wallet runtime validation failed',b'account wallet disabled configuration refused',b'account wallet blocked startup'):
            with patch.object(c,'inspect',return_value={'State':{'Running':True}}),patch.object(c,'command',return_value=marker+b' world initialized'),self.assertRaises(RuntimeError):c.ready('unused',wallet=True)
    def test_valid_startup(self):
        with patch.object(c,'inspect',return_value={'State':{'Running':True}}),patch.object(c,'command',side_effect=[b'World initialized',b'exact /proc/1/exe']):c.ready('exact',wallet=True)
    def test_no_player_rows_in_metadata_queries(self):
        self.assertEqual(len(c.WALLET_SCHEMA_QUERIES),4)
        for q in c.WALLET_SCHEMA_QUERIES:self.assertIn('FROM information_schema.',q);self.assertNotIn('FROM acore_characters.',q)
if __name__=='__main__':unittest.main()
