import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('cloud_outfits', Path(__file__).parents[1] /
                                            'tools/deployment/cloud_activation.py')
cloud = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cloud)


class AccountOutfitReadbackTests(unittest.TestCase):
    def test_exact_readonly_query_and_flag_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('worldserver', 'apply.sql', 'rollback.sql', 'status.json'):
                (root / name).write_text(name)
            query = ('SELECT JSON_ARRAY(c.account,o.guid,c.name,o.name,o.appearances) FROM '
                     'acore_characters.character_appearance_outfit o JOIN acore_characters.characters c '
                     'ON c.guid=o.guid ORDER BY c.account,o.guid,HEX(o.name)')
            package = dict(schema=1, target='cloud', id='area52-outfit-test', verification_query=query,
                           account_outfit_readback=True, account_outfit_recovery_rows_sha256=['a' * 64],
                           extensions_dll='excluded', publication_scope='cloud_server_only', publish=[],
                           requires_client_closed=False, binary='worldserver', apply='apply.sql',
                           rollback='rollback.sql', status='status.json', runner_sha256=cloud.digest(cloud.__file__),
                           artifacts=[dict(path=p.name, sha256=cloud.digest(p)) for p in root.iterdir()])
            cloud.validate(package, root)
            for suffix in (' FOR UPDATE', ' INTO OUTFILE x', '; DELETE FROM account'):
                package['verification_query'] = query + suffix
                with self.assertRaisesRegex(RuntimeError, 'allowlisted'):
                    cloud.validate(package, root)
            package['verification_query'] = query
            for value in (1, 'true', None):
                package['account_outfit_readback'] = value
                with self.assertRaisesRegex(RuntimeError, 'Invalid account outfit readback'):
                    cloud.validate(package, root)
            package['account_outfit_readback'] = True
            package['account_outfit_recovery_rows_sha256'] = ['not-a-digest']
            with self.assertRaisesRegex(RuntimeError, 'Invalid account outfit recovery'):
                cloud.validate(package, root)

    def test_absent_table_never_queried(self):
        with patch.object(cloud, 'sql', side_effect=[b'legacy\n', b'0\n']) as sql:
            actual = cloud.readback(dict(verification_query='original', account_outfit_readback=True))
        self.assertEqual(actual, hashlib.sha256(b'legacy\n0\n').hexdigest())
        self.assertEqual(sql.call_count, 2)

    def test_present_rows_participate_in_complete_digest(self):
        with patch.object(cloud, 'sql', side_effect=[b'legacy\n', b'1\n', b'1\t41\t42\n']):
            actual = cloud.readback(dict(verification_query='original', account_outfit_readback=True))
        self.assertEqual(actual, hashlib.sha256(b'legacy\n1\n1\t41\t42\n').hexdigest())

    def test_invalid_or_empty_existence_fails_closed(self):
        for value in (b'', b'2\n', b'1'):
            with patch.object(cloud, 'sql', side_effect=[b'legacy\n', value]):
                with self.assertRaisesRegex(RuntimeError, 'Invalid account outfit table'):
                    cloud.readback(dict(verification_query='original', account_outfit_readback=True))

    def test_failed_account_read_is_not_empty_success(self):
        with patch.object(cloud, 'sql', side_effect=[b'legacy\n', b'1\n', RuntimeError('read failed')]):
            with self.assertRaisesRegex(RuntimeError, 'read failed'):
                cloud.readback(dict(verification_query='original', account_outfit_readback=True))

    def test_empty_table_recovery_and_mismatched_result(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'rollback.sql').write_text('SELECT 1;')
            package = dict(before_rows_sha256='before', after_rows_sha256='after',
                           rollback_rows_sha256='retained', rollback='rollback.sql',
                           account_outfit_readback=True, account_outfit_recovery_rows_sha256=['empty'])
            with patch.object(cloud, 'readback', side_effect=['empty', 'retained']), patch.object(cloud, 'sql') as sql:
                cloud.restore_rows(package, root)
                sql.assert_called_once()
            with patch.object(cloud, 'readback', side_effect=['empty', 'wrong']), patch.object(cloud, 'sql'):
                with self.assertRaisesRegex(RuntimeError, 'Rollback row mismatch'):
                    cloud.restore_rows(package, root)
            for current in ('drift', 'unreviewed'):
                with patch.object(cloud, 'readback', return_value=current), patch.object(cloud, 'sql') as sql:
                    with self.assertRaisesRegex(RuntimeError, 'unexpected database state'):
                        cloud.restore_rows(package, root)
                    sql.assert_not_called()
            with patch.object(cloud, 'readback', return_value='retained'), patch.object(cloud, 'sql') as sql:
                cloud.restore_rows(package, root)
                sql.assert_not_called()


if __name__ == '__main__':
    unittest.main()
