import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'tools/deployment'))
import publish_package as publisher


class API:
    def __init__(self, journal):
        self.journal = journal
        self.head = 'base'
        self.updated = False
        self.exists = True
        self.writes = 0
        self.creates = 0
        self.stale_heads = 0
        self.stale_files = 0
        self.read_errors = 0
        self.lost_response = False
        self.apply_write = True
        self.descendant = False
        self.conflicting_files = False
        self.corrupt_new = False
        self.read_refs = []

    def api(self, endpoint, data=None, method=None, missing=False):
        if '/git/ref/heads/' in endpoint:
            if not self.exists:
                return None
            if self.updated and self.read_errors:
                self.read_errors -= 1
                raise TimeoutError('sensitive response body must not be reported')
            if self.updated and self.stale_heads:
                self.stale_heads -= 1
                return {'object': {'sha': 'base'}}
            return {'object': {'sha': self.head}}
        if '/compare/' in endpoint:
            return {'status': 'ahead' if self.descendant else 'diverged'}
        if endpoint.endswith('/git/commits/base'):
            return {'tree': {'sha': 'tree-base'}}
        if endpoint.endswith('/git/blobs'):
            self.creates += 1
            return {'sha': 'blob'}
        if endpoint.endswith('/git/trees'):
            return {'sha': 'tree-new'}
        if endpoint.endswith('/git/commits'):
            return {'sha': 'new'}
        if '/git/refs/heads/' in endpoint or endpoint.endswith('/git/refs'):
            if self.exists:
                assert method == 'PATCH' and data == {'sha': 'new', 'force': False}
            else:
                assert data == {'ref': 'refs/heads/main', 'sha': 'new'}
            record = json.loads(self.journal.read_text())
            assert record['new_commit'] == 'new' and record['status'] == 'ref_update_attempted'
            self.writes += 1
            self.updated = True
            if self.apply_write:
                self.exists = True
                self.head = 'child' if self.descendant else 'new'
            if self.lost_response:
                raise TimeoutError('sensitive write response body')
            return {}
        raise AssertionError(endpoint)

    def file(self, repo, path, ref='main'):
        self.read_refs.append(ref)
        if ref == 'base':
            return b'old', 'old-blob'
        if ref == 'new' and self.stale_files:
            self.stale_files -= 1
            return None, None
        if (ref == 'child' and self.conflicting_files) or (ref == 'new' and self.corrupt_new):
            return b'conflict', 'conflict-blob'
        return b'qualified', 'blob'


class CommitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.journal = Path(self.temp.name) / 'intent.json'
        self.api = API(self.journal)
        self.sleep = patch.object(publisher.time, 'sleep').start()
        self.addCleanup(patch.stopall)

    def commit(self, files=None):
        return publisher.commit_files(self.api, 'owner/repo', 'main', files or {'f': b'qualified'},
                                      'publish', 'base', self.journal)

    def test_stale_branch_read_retries_without_repeating_write(self):
        self.api.stale_heads = 2
        self.assertEqual(self.commit(), 'new')
        self.assertEqual(self.api.writes, 1)
        self.assertEqual(self.sleep.call_count, 2)
        self.assertEqual(json.loads(self.journal.read_text())['status'], 'verified')

    def test_stale_immutable_file_read_retries(self):
        self.api.stale_files = 2
        self.assertEqual(self.commit(), 'new')
        self.assertEqual(self.api.writes, 1)

    def test_lost_successful_write_response_reconciles(self):
        self.api.lost_response = True
        self.assertEqual(self.commit(), 'new')
        self.assertEqual(self.api.writes, 1)
        self.assertNotIn('sensitive', self.journal.read_text())

    def test_new_branch_lost_response_is_not_recreated(self):
        self.api.exists = False
        self.api.lost_response = True
        self.assertEqual(self.commit(), 'new')
        self.assertEqual(self.commit(), 'new')
        self.assertEqual(self.api.writes, 1)

    def test_permanent_payload_mismatch_retains_hash_diagnostics(self):
        self.api.corrupt_new = True
        with self.assertRaisesRegex(RuntimeError, 'new:f'):
            self.commit()
        record = json.loads(self.journal.read_text())
        hashes = record['readback']['mismatches']['new:f']
        self.assertEqual(hashes['expected_sha256'], publisher.sha(b'qualified'))
        self.assertEqual(hashes['actual_sha256'], publisher.sha(b'conflict'))
        self.assertEqual(self.api.writes, 1)

    def test_transient_read_exception_retries(self):
        self.api.read_errors = 1
        self.assertEqual(self.commit(), 'new')
        self.assertEqual(self.api.writes, 1)

    def test_uncertain_unapplied_write_stops_and_resume_does_not_write(self):
        self.api.apply_write = False
        self.api.lost_response = True
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError, 'No write was retried'):
                self.commit()
        self.assertEqual(self.api.writes, 1)
        self.assertEqual(self.api.creates, 1)
        self.assertNotIn('sensitive', self.journal.read_text())
        self.assertEqual(json.loads(self.journal.read_text())['write_error_type'], 'TimeoutError')

    def test_matching_descendant_preserves_unrelated_concurrent_commit(self):
        self.api.descendant = True
        self.assertEqual(self.commit(), 'child')
        self.assertIn('new', self.api.read_refs)
        self.assertIn('child', self.api.read_refs)

    def test_descendant_overwriting_payload_is_rejected(self):
        self.api.descendant = True
        self.api.conflicting_files = True
        with self.assertRaisesRegex(RuntimeError, 'child:f'):
            self.commit()
        self.assertEqual(self.api.writes, 1)
        self.assertEqual(self.sleep.call_count, 4)

    def test_diverged_branch_is_rejected(self):
        self.api.apply_write = False
        self.api.head = 'fork'
        # Exercise verification directly; the normal pre-write guard also rejects drift.
        with self.assertRaisesRegex(RuntimeError, 'observed head fork'):
            publisher.verify_commit(self.api, 'owner/repo', 'main', {'f': b'qualified'}, 'new', 'base')
        self.assertEqual(self.api.writes, 0)

    def test_completed_journal_reuse_has_no_write(self):
        self.assertEqual(self.commit(), 'new')
        self.assertEqual(self.commit(), 'new')
        self.assertEqual(self.api.writes, 1)

    def test_changed_scope_is_rejected(self):
        self.commit()
        with self.assertRaisesRegex(RuntimeError, 'scope'):
            self.commit({'f': b'different'})
        self.assertEqual(self.api.writes, 1)

    def test_generated_notes_resume_uses_immutable_original(self):
        self.commit()
        self.assertEqual(publisher.resume_journal(self.api, 'owner/repo', 'main', self.journal), 'new')
        self.assertEqual(self.api.writes, 1)
        self.api.corrupt_new = True
        with self.assertRaisesRegex(RuntimeError, 'payload differs'):
            publisher.resume_journal(self.api, 'owner/repo', 'main', self.journal)

    def test_preexisting_matching_content_records_receipt_without_commit(self):
        self.api.head = 'already'
        self.assertEqual(self.commit(), 'already')
        self.assertEqual(self.api.writes, 0)
        self.assertEqual(self.api.creates, 0)
        self.assertEqual(json.loads(self.journal.read_text())['verified_commit'], 'already')


if __name__ == '__main__':
    unittest.main()
