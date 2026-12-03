import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock
from datetime import datetime
from zoneinfo import ZoneInfo

TOOLS = Path(__file__).parents[1] / 'tools/deployment'
sys.path.insert(0, str(TOOLS))
import activate
import announce_package
import publish_package
import stage_publication
from publication_common import payload, sha


class Response:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self):
        return json.dumps(self.value).encode()


class API:
    def __init__(self):
        self.files = {}

    def file(self, repo, path):
        return self.files.get(path), None

    def put(self, repo, path, data, message):
        self.files[path] = data


class PublicationTests(unittest.TestCase):
    def test_source_branch_preflight_baseline_matching_retry_and_conflict(self):
        (self.root / 'source.txt').write_bytes(b'qualified')
        config = {'source_repo': 'owner/source', 'source_branch': 'fix/test',
                  'source_base': 'baseline', 'source_files': [{'artifact': 'source.txt', 'path': 'source.txt'}]}
        api = Mock()
        for head in (None, 'baseline', 'published'):
            api.api.return_value = {'object': {'sha': head}} if head else None
            api.file.return_value = (b'qualified', 'blob')
            publish_package.validate_source_branch(api, self.root, config)
        api.file.return_value = (b'conflict', 'blob')
        with self.assertRaisesRegex(RuntimeError, 'differs'):
            publish_package.validate_source_branch(api, self.root, config)

    def test_source_append_requires_exact_base_and_never_forces(self):
        api = Mock()
        api.file.side_effect = [(None, None), (b'qualified', 'blob')]
        api.api.side_effect = [
            {'object': {'sha': 'base'}}, {'tree': {'sha': 'oldtree'}},
            {'sha': 'blob'}, {'sha': 'newtree'}, {'sha': 'newcommit'},
            {}, {'object': {'sha': 'newcommit'}}]
        self.assertEqual(publish_package.commit_files(api, 'repo', 'fix/test',
                         {'new.txt': b'qualified'}, 'Publish', 'base'), 'newcommit')
        self.assertIn(unittest.mock.call('repos/repo/git/refs/heads/fix/test',
                      {'sha': 'newcommit', 'force': False}, method='PATCH'), api.api.call_args_list)
        api.reset_mock()
        api.api.side_effect = None
        api.api.return_value = {'object': {'sha': 'unexpected'}}
        api.file.side_effect = None
        api.file.return_value = (b'other', None)
        with self.assertRaisesRegex(RuntimeError, 'differs'):
            publish_package.commit_files(api, 'repo', 'fix/test', {'new.txt': b'qualified'}, 'Publish', 'base')
        self.assertEqual(api.api.call_count, 1)

    def test_new_package_stages_current_tools_and_refuses_replacement(self):
        root = self.root / 'publication'
        root.mkdir()
        (root / 'config.json').write_text('{"id":"future-package"}')
        (root / 'notes.md').write_text('New notes')
        (root / 'snapshot.py').write_text('# package-specific snapshot')
        manifest = self.root / 'package.json'
        manifest.write_text('{"id":"future-package","artifacts":[]}')
        stage_publication.stage(manifest)
        package = json.loads(manifest.read_text())
        activate.check_publication_templates(package, self.root)
        for name in stage_publication.FILES:
            self.assertEqual((root / name).read_bytes(), (TOOLS / name).read_bytes())
        for item in package['artifacts']:
            self.assertEqual(item['sha256'], sha((self.root / item['path']).read_bytes()))
        before = manifest.read_bytes()
        with self.assertRaisesRegex(RuntimeError, 'already staged'):
            stage_publication.stage(manifest)
        self.assertEqual(manifest.read_bytes(), before)
        (root / 'publish_package.py').write_text('# obsolete publisher')
        with self.assertRaisesRegex(RuntimeError, 'outdated'):
            activate.check_publication_templates(package, self.root)

    def test_client_package_stages_current_tools_and_rejects_obsolete_feed_publisher(self):
        root = self.root / 'publication'
        root.mkdir()
        (root / 'config.json').write_text('{"id":"future-client","client_release":true}')
        for name in ('notes.md','snapshot.py','release-config.json','release/manifest.json','release/area52.json',
                     'release/PATCH-NOTES.md','release-baseline/PATCH-NOTES.md',
                     'release-baseline/manifest.json','release-baseline/area52.json'):
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('{}')
        manifest = self.root / 'package.json'
        manifest.write_text('{"id":"future-client","artifacts":[]}')
        stage_publication.stage(manifest)
        package = json.loads(manifest.read_text())
        activate.check_publication_templates(package, self.root)
        self.assertEqual((root/'publish_client_release.py').read_bytes(),(TOOLS/'publish_client_release.py').read_bytes())
        (root/'publish_client_release.py').write_text('# stale')
        with self.assertRaisesRegex(RuntimeError, 'outdated'):
            activate.check_publication_templates(package, self.root)

    def test_publication_uses_bridge_cwd_and_retains_absolute_payload(self):
        script = self.root / 'publisher.py'
        script.write_text('pass')
        def inspect_bridge(*args, **kwargs):
            payload = Path(kwargs['env']['AREA52_PACKAGE_DIR'])
            transaction = Path(kwargs['env']['AREA52_TRANSACTION_DIR'])
            self.assertEqual((payload / 'publisher.py').read_text(), 'pass')
            (transaction / 'publication').mkdir(parents=True, exist_ok=True)
            (transaction / 'publication/source.json').write_text('saved receipt')
            raise RuntimeError('readback failed')

        with patch.object(activate.subprocess, 'run', side_effect=inspect_bridge):
            with self.assertRaisesRegex(RuntimeError, 'readback failed'):
                activate.run_step({'script': 'publisher.py', 'args': [], 'timeout': 30}, self.root,
                                  self.root / 'transaction', publication=True)
        self.assertEqual((self.root / 'transaction/publication/source.json').read_text(), 'saved receipt')
        self.assertEqual(script.read_text(), 'pass')
        with patch.object(activate.subprocess, 'run') as run:
            activate.run_step({'script': 'publisher.py', 'args': [], 'timeout': 30}, self.root,
                              self.root / 'transaction', publication=True)
            self.assertEqual(run.call_args.kwargs['cwd'], TOOLS.resolve())
            self.assertTrue(Path(run.call_args.kwargs['env']['AREA52_PACKAGE_DIR']).is_absolute())
            activate.run_step({'script': 'publisher.py', 'args': [], 'timeout': 30}, self.root,
                              self.root / 'transaction')
            self.assertEqual(run.call_args.kwargs['cwd'], self.root)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.api = API()
        self.config = {'id': 'test-package', 'title': 'Repair', 'notes_repo': 'owner/notes',
                       'discord_channel': '123', 'notes_url': 'https://github.com/owner/notes'}
        self.now = datetime(2026, 10, 16, 12, tzinfo=ZoneInfo('America/Los_Angeles'))
        (self.root / 'notes.md').write_text('Repair notes')
        (self.root / 'progress.json').write_text(json.dumps({'reporting_date': '2026-10-16'}))
        (self.root / 'progress.png').write_bytes(b'image')
        self.enterContext(patch.object(announce_package, 'save'))
        self.receipt = 'docs/publication/test-package/discord-receipt.json'

    def send(self, first=True, failure=None):
        expected = payload(self.config, 'Repair notes', first)
        calls = []

        def http(request, **kwargs):
            calls.append(request.get_method())
            if request.get_method() == 'POST':
                self.assertIn(self.receipt, self.api.files)
                if failure == 'send':
                    raise TimeoutError()
                return Response({'id': '456'})
            if request.full_url.endswith('/messages/456'):
                if failure == 'readback':
                    raise TimeoutError()
                expected['embeds'][0]['description'] = expected['embeds'][0]['description'].strip()
                return Response({'id': '456', 'content': expected['content'], 'embeds': expected['embeds']})
            return Response({'channel_id': '123', 'guild_id': '789'})

        with patch.object(announce_package, 'urlopen', side_effect=http), patch.object(announce_package, 'verify_image') as image:
            result = announce_package.deliver(self.config, self.root, self.api, 'https://discord.com/api/webhooks/test', self.now)
        return result, calls, image

    def test_first_post_image_only_and_completed_retry_no_post(self):
        result, calls, image = self.send()
        self.assertTrue(result['includes_progress'])
        self.assertEqual(calls.count('POST'), 1)
        image.assert_called_once()
        result, calls, image = self.send()
        self.assertEqual(calls, [])

    def test_later_post_has_no_image_or_table(self):
        self.api.files['docs/publication/daily/2026-10-16.json'] = b'{}'
        result, calls, image = self.send(False)
        self.assertFalse(result['includes_progress'])
        image.assert_not_called()
        self.assertNotIn('attachments', payload(self.config, 'Repair notes', False))
        with self.assertRaisesRegex(RuntimeError, 'tables'):
            payload(self.config, '| Category | VERIFIED |', True)

    def test_explicit_progress_keeps_existing_daily_reservation(self):
        path = 'docs/publication/daily/2026-10-16.json'
        self.api.files[path] = b'{"first_package":"earlier"}'
        self.config['include_progress'] = True
        result, calls, image = self.send(True)
        self.assertTrue(result['includes_progress'])
        image.assert_called_once()
        self.assertEqual(self.api.files[path], b'{"first_package":"earlier"}')

    def test_readback_failure_saves_id_and_retry_only_reads(self):
        with self.assertRaises(TimeoutError):
            self.send(failure='readback')
        self.assertEqual(json.loads(self.api.files[self.receipt])['message_id'], '456')
        result, calls, image = self.send()
        self.assertNotIn('POST', calls)
        self.assertEqual(result['status'], 'complete')

    def test_uncertain_send_never_posts_again(self):
        with self.assertRaisesRegex(RuntimeError, 'uncertain'):
            self.send(failure='send')
        with self.assertRaisesRegex(RuntimeError, 'uncertain'):
            self.send()

    def test_previous_day_does_not_suppress_today(self):
        self.api.files['docs/publication/daily/2026-10-15.json'] = b'{}'
        self.assertTrue(self.send()[0]['includes_progress'])

    def test_readback_accepts_discord_trimmed_outer_whitespace(self):
        (self.root / 'notes.md').write_text('Repair notes\n')
        self.assertEqual(self.send()[0]['status'], 'complete')

    def test_readback_still_rejects_changed_description(self):
        (self.root / 'notes.md').write_text('Different repair notes')
        with self.assertRaisesRegex(RuntimeError, 'text readback differs'):
            self.send()
        self.assertEqual(json.loads(self.api.files[self.receipt])['status'], 'sent')

    def test_stale_progress_refused_before_send(self):
        (self.root / 'progress.json').write_text('{"reporting_date":"2026-10-15"}')
        with self.assertRaisesRegex(RuntimeError, 'Pacific'):
            self.send()
        self.assertNotIn(self.receipt, self.api.files)

    def test_source_retry_checks_remote_bytes_without_another_commit(self):
        api = Mock()
        api.api.return_value = {'object': {'sha': 'already-pushed'}}
        api.file.return_value = (b'qualified-patch', 'blob')
        self.assertEqual(publish_package.commit_files(api, 'owner/repo', 'fix/branch',
                         {'repair.patch': b'qualified-patch'}, 'message', 'base'), 'already-pushed')
        self.assertEqual(api.api.call_count, 1)
        api.file.return_value = (b'unrelated-changes', 'blob')
        with self.assertRaisesRegex(RuntimeError, 'differs'):
            publish_package.commit_files(api, 'owner/repo', 'fix/branch',
                                         {'repair.patch': b'qualified-patch'}, 'message', 'base')

    def test_resume_requires_exact_manifest_and_does_not_restart(self):
        transaction = self.root / 'transaction'
        transaction.mkdir()
        (transaction / 'package.json').write_text(json.dumps({'id': 'original'}))
        with self.assertRaisesRegex(RuntimeError, 'immutable'):
            activate.resume_publish({'id': 'changed'}, transaction)
        package = {'id': 'original', 'expected_binary_sha256': 'new', 'artifacts': [], 'replacements': []}
        (transaction / 'package.json').write_text(json.dumps(package))
        (transaction / 'state.json').write_text('{"status":"publish_failed"}')
        with patch.object(activate, 'validate'), patch.object(activate, 'ready'), patch.object(activate, 'digest', return_value='same'), patch.object(activate, 'current_binary', return_value='new'), patch.object(activate, 'publish') as publish, patch.object(activate, 'compose') as compose, patch.object(activate, 'gm') as gm:
            activate.resume_publish(package, transaction)
            publish.assert_called_once()
            compose.assert_not_called()
            gm.assert_not_called()


if __name__ == '__main__':
    unittest.main()
