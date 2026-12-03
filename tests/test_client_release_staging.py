import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / 'tools/deployment'
sys.path.insert(0, str(TOOLS))
import publish_client_release as release


class ClientReleaseRetryTests(unittest.TestCase):
    def test_missing_release_notes_fails_before_network(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for folder in ('release', 'release-baseline'):
                (root / folder).mkdir()
                for name in ('manifest.json', 'area52.json', 'PATCH-NOTES.md'):
                    (root / folder / name).write_text('fixture')
            release.validate_inputs(root)
            for folder in ('release', 'release-baseline'):
                notes = root / folder / 'PATCH-NOTES.md'
                notes.unlink()
                with patch.object(release, 'GitHub', side_effect=AssertionError('Network before input validation')):
                    with self.assertRaisesRegex(RuntimeError, folder + '/PATCH-NOTES.md'):
                        release.execute_locked(root, root / 'tx', 'preflight')
                notes.write_text('')
                with self.assertRaisesRegex(RuntimeError, 'empty'):
                    release.validate_inputs(root)
                notes.write_text('fixture')

    def test_repository_publication_lock_serializes_worker_and_package(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'release-config.json').write_text(json.dumps({'repo':'fixture/catalog-publication-lock'}))
            calls=[]
            def first(*args):
                calls.append('first')
                with self.assertRaises(OSError):
                    release.execute(root,root/'tx','preflight')
            with patch.object(release,'execute_locked',side_effect=first):
                release.execute(root,root/'tx','preflight')
            with patch.object(release,'execute_locked',side_effect=lambda *args:calls.append('second')):
                release.execute(root,root/'tx','preflight')
            self.assertEqual(calls,['first','second'])

    def test_remote_readback_recovers_lost_upload_response(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'chunk.bin'
            path.write_bytes(b'qualified')
            remote = {}
            calls = []
            def upload(name, source, replace):
                calls.append(name)
                remote[name] = release.sha(source.read_bytes())
                raise RuntimeError('Lost response')
            records = [('chunk.bin', path, False)]
            # The same run now resolves a lost response by exact hash readback.
            release.reconcile_assets(records, remote.get, upload)
            release.reconcile_assets(records, remote.get, upload)
            self.assertEqual(calls, ['chunk.bin'])

    def test_conflicting_immutable_backup_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'backup.json'
            path.write_bytes(b'expected')
            with self.assertRaises(RuntimeError):
                release.reconcile_assets([('backup.json', path, False)], lambda _: 'different',
                                         lambda *args: self.fail('Unexpected overwrite'))

    def test_canonical_replacement_requires_hash_readback(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'manifest.json'
            path.write_bytes(b'candidate')
            calls = []
            with self.assertRaises(RuntimeError):
                release.reconcile_assets([('manifest.json', path, True)], lambda _: 'old',
                                         lambda *args: calls.append(args))
            self.assertEqual(len(calls), 1)


if __name__ == '__main__':
    unittest.main()
