import hashlib
import contextlib
import json
from pathlib import Path
import sys
import unittest
import tempfile
import types
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/deployment'))
import development_activation as activation


class CosmeticRollbackTests(unittest.TestCase):
    def test_old_packages_do_not_add_queries(self):
        with patch.object(activation, 'sql') as sql:
            activation.check_cosmetic_rollback({})
            sql.assert_not_called()

    def test_safe_baseline_uses_only_read_query(self):
        with patch.object(activation, 'sql', return_value=b'0\n') as sql:
            activation.check_cosmetic_rollback({'featured_cosmetic_v2_rollback_guard': True})
            query = sql.call_args.args[0]
            self.assertTrue(query.startswith('SELECT COUNT(*)'))
            self.assertIn('area52_build_revision', query)
            self.assertIn("'$.wire'", query)
            self.assertIn("'2:'", query)

    def test_new_revision_rejects_without_mutating_saved_state(self):
        state = {'revisions': [{'wire': '###AREA52_FEATURED_COSMETICS\n2:1,2,3,4,5,6'.encode().hex()}],
                 'claims': [42], 'appearances': [11, 22], 'files': ['candidate', 'retained']}
        before = hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()
        with patch.object(activation, 'sql', return_value=b'1\n'), patch.object(activation, 'command') as command:
            with self.assertRaisesRegex(RuntimeError, 'Rollback blocked'):
                activation.check_cosmetic_rollback({'featured_cosmetic_v2_rollback_guard': True})
            command.assert_not_called()
        self.assertEqual(before, hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest())

    def test_query_failure_and_unknown_results_fail_closed(self):
        for result in (b'', b'NULL\n', b'abc\n', b'2\n'):
            with patch.object(activation, 'sql', return_value=result):
                with self.assertRaises(RuntimeError):
                    activation.check_cosmetic_rollback({'featured_cosmetic_v2_rollback_guard': True})
        with patch.object(activation, 'sql', side_effect=RuntimeError('unavailable')):
            with self.assertRaises(RuntimeError):
                activation.check_cosmetic_rollback({'featured_cosmetic_v2_rollback_guard': True})

    def test_actual_failure_path_retains_candidate_when_new_revisions_exist(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payload = root / 'payload'
            payload.mkdir()
            realm = root / 'realm'
            realm.mkdir()
            status = realm / 'status.json'
            status.write_text('before')
            for name in ('worldserver', 'apply.sql', 'rollback.sql', 'status.json'):
                (payload / name).write_text(name)
            query = 'SELECT JSON_ARRAY(`id`) FROM spell_group WHERE id=1 ORDER BY `id`;'
            package = dict(schema=1, target='development', id='six-cosmetic-failure-fixture',
                           extensions_dll='excluded', publication_scope='development_only', publish=[],
                           requires_client_closed=False, binary='worldserver', apply='apply.sql',
                           rollback='rollback.sql', status='status.json', verification_query=query,
                           featured_cosmetic_v2_rollback_guard=True,
                           runner_sha256=activation.digest(activation.__file__),
                           before_rows_sha256=hashlib.sha256(b'before').hexdigest(),
                           after_rows_sha256=hashlib.sha256(b'after').hexdigest(),
                           artifacts=[dict(path=p.name, sha256=activation.digest(p)) for p in payload.iterdir()])
            manifest = payload / 'package.json'
            manifest.write_text(json.dumps(package))
            reads = iter((b'before', b'after'))
            statements = []
            def sql(statement):
                statements.append(statement)
                if statement == query:
                    return next(reads)
                return b'1' if statement.startswith('SELECT COUNT(*)') else b''
            with contextlib.ExitStack() as stack:
                stack.enter_context(patch.dict('sys.modules', {'fcntl': types.SimpleNamespace(LOCK_EX=1, LOCK_NB=2, flock=lambda *args: None)}))
                for name, value in (('ROOT', realm), ('STATUS', status)):
                    stack.enter_context(patch.object(activation, name, value))
                for name, value in (('preflight', {}), ('create_args', ['fixture-create']),
                                    ('report_development_players', 0), ('check_deployment_target', None),
                                    ('inspect', {'Id': 'preserved'})):
                    stack.enter_context(patch.object(activation, name, return_value=value))
                command = stack.enter_context(patch.object(activation, 'command', return_value=b''))
                stack.enter_context(patch.object(activation, 'sql', side_effect=sql))
                stack.enter_context(patch.object(activation.subprocess, 'run', return_value=types.SimpleNamespace(returncode=0)))
                stack.enter_context(patch.object(activation, 'ready', side_effect=RuntimeError('startup verification failed')))
                with self.assertRaisesRegex(RuntimeError, 'Rollback blocked'):
                    activation.run(manifest, False)
            state = json.loads((realm / 'deployments' / package['id'] / 'state.json').read_text())
            self.assertEqual(state['status'], 'rollback_blocked')
            calls = [call.args[0] for call in command.call_args_list]
            self.assertNotIn(['docker', 'rm', activation.WORLD], calls)
            self.assertNotIn(['docker', 'rename', activation.retained_name(package), activation.WORLD], calls)
            self.assertEqual(status.read_text(), 'status.json')
            self.assertFalse(any('rollback.sql' in statement for statement in statements))


if __name__ == '__main__':
    unittest.main()
