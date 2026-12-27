import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).parents[1]/'tools/deployment'
spec = importlib.util.spec_from_file_location('shadowseer_coordinator_tests', TOOLS/'cloud_release_activation.py')
coordinator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(coordinator)
import shadowseer_publication_recovery as recovery

PACKAGE = Path(__file__).parents[2]/'package/area52-shadowseer-cloud-20261222-r3'
RETAINED = unittest.skipUnless((PACKAGE/'package.json').is_file(), 'Retained private release fixture required')


class Recovery(unittest.TestCase):
    @unittest.skipUnless(os.name == 'nt', 'Windows private publication alias')
    def test_actual_alias_containment_with_missing_client_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            tx = base/'original-private-transaction'
            tx.mkdir()
            alias = coordinator.publication_transaction(tx, True, base/'links')
            try:
                destination = alias/'recovery/fixture'
                destination.mkdir(parents=True)
                self.assertTrue(recovery.reviewed_path(destination/'client', destination/'client/Interface/AddOns/Area52MysticRules/Rules.lua'))
                self.assertFalse(recovery.reviewed_path(destination/'client', destination/'client-other/Rules.lua'))
            finally:
                if alias.resolve() == tx.resolve() and tx.resolve().is_relative_to(base.resolve()):
                    os.rmdir(alias)

    @RETAINED
    def test_exact_manifest_only_and_original_coordinator_validation(self):
        self.assertTrue(recovery.matches_manifest(PACKAGE/'package.json'))
        self.assertTrue(coordinator.shadowseer_recovery(PACKAGE/'package.json'))
        coordinator.validate(PACKAGE/'package.json')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            packet = json.loads((PACKAGE/'package.json').read_text())
            packet['id'] = 'area52-unrelated-fixture'
            (root/'package.json').write_text(json.dumps(packet))
            self.assertFalse(recovery.matches_manifest(root/'package.json'))
            with self.assertRaisesRegex(ValueError, 'coordinator mismatch'):
                coordinator.validate(root/'package.json')

    def test_recovery_code_pin_cannot_change(self):
        original = coordinator.sha
        def changed(path):
            if Path(path).name == 'package.json':
                return coordinator.RECOVERY_MANIFEST
            return '0'*64 if Path(path).name == 'shadowseer_publication_recovery.py' else original(path)
        with patch.object(coordinator, 'sha', side_effect=changed):
            with self.assertRaisesRegex(ValueError, 'helper changed'):
                coordinator.shadowseer_recovery(PACKAGE/'package.json')

    def test_unknown_packet_never_uses_legacy_runner_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'package.json'
            path.write_text(json.dumps({'id': 'area52-unrelated-fixture', 'target': 'cloud_release',
                'extensions_dll': 'excluded', 'requires_client_closed': False,
                'runner_sha256': recovery.RUNNER, 'artifacts': []}))
            self.assertFalse(recovery.matches_manifest(path))
            with self.assertRaisesRegex(ValueError, 'coordinator mismatch'):
                coordinator.validate(path)

    @RETAINED
    def test_completed_server_required_and_inputs_immutable(self):
        before = (PACKAGE/'package.json').read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            tx = Path(directory)
            (tx/'receipt.json').write_text(json.dumps({'done': []}))
            with self.assertRaisesRegex(ValueError, 'completed server'):
                recovery.validate_sources(PACKAGE, tx)
            (tx/'receipt.json').write_text(json.dumps({'done': ['server_activate']}))
            rows, source = recovery.validate_sources(PACKAGE, tx)
            self.assertGreater(len(rows), 0)
            self.assertEqual(recovery.digest(source), recovery.VERIFIER)
        self.assertEqual(before, (PACKAGE/'package.json').read_bytes())

    @RETAINED
    def test_readonly_bridge_cleanup_and_persistent_bridge_integrity(self):
        data = b'reviewed addon fixture'
        inventory = {'Interface/AddOns/Area52MysticRules/Rules.lua': hashlib.sha256(data).hexdigest()}
        def populate(root, destination, rows, source, config):
            for row in rows:
                relative = Path(row['path']).relative_to('cloud/publication')
                target = destination/'publication'/relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(root/row['path'], target)
            shutil.copy2(source, destination/'publication/verify_channel_promotion.py')
            target = destination/'client'/next(iter(inventory))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            (destination/'ready.json').write_text(json.dumps({'original_manifest_sha256': recovery.MANIFEST,
                'verifier_sha256': recovery.VERIFIER, 'reviewed_addon_files': inventory}))
        with tempfile.TemporaryDirectory() as directory:
            tx = Path(directory)
            (tx/'receipt.json').write_text(json.dumps({'done': ['server_activate']}))
            original = (tx/'receipt.json').read_bytes()
            with patch.object(recovery, 'populate', side_effect=populate), patch.object(recovery, 'reviewed_inventory', return_value=inventory):
                with recovery.publication_bridge(PACKAGE, tx, {}, True) as root:
                    temporary = root.parent
                    self.assertTrue((root/'verify_channel_promotion.py').is_file())
                    self.assertFalse((tx/'recovery').exists())
                self.assertFalse(temporary.exists())
                with recovery.publication_bridge(PACKAGE, tx, {}, False) as root:
                    destination = root.parent
                self.assertTrue((destination/'ready.json').is_file())
                (destination/'client'/next(iter(inventory))).write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError, 'addon changed'):
                    with recovery.publication_bridge(PACKAGE, tx, {}, False):
                        self.fail('Altered bridge accepted')
            self.assertEqual(original, (tx/'receipt.json').read_bytes())

    @RETAINED
    def test_readonly_population_failure_removes_only_temporary_bridge(self):
        locations = []
        def fail(root, destination, rows, source, config):
            locations.append(destination)
            raise RuntimeError('transport fixture failure')
        with tempfile.TemporaryDirectory() as directory:
            tx = Path(directory)
            (tx/'receipt.json').write_text(json.dumps({'done': ['server_activate']}))
            with patch.object(recovery, 'populate', side_effect=fail):
                with self.assertRaisesRegex(RuntimeError, 'transport fixture'):
                    with recovery.publication_bridge(PACKAGE, tx, {}, True):
                        self.fail('Failed population accepted')
            self.assertFalse(locations[0].exists())
            self.assertFalse((tx/'recovery').exists())

    def test_bridge_inventory_cannot_be_reduced(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'publication').mkdir()
            (root/'publication/verify_channel_promotion.py').write_bytes((TOOLS.parent/'verify_channel_promotion.py').read_bytes())
            fixture_hash = recovery.digest(root/'publication/verify_channel_promotion.py')
            with patch.object(recovery, 'VERIFIER', fixture_hash):
                (root/'ready.json').write_text(json.dumps({'original_manifest_sha256': recovery.MANIFEST,
                    'verifier_sha256': fixture_hash, 'reviewed_addon_files': {}}))
                with self.assertRaisesRegex(ValueError, 'inventory missing'):
                    recovery.verify_bridge(PACKAGE, root, [])

    def test_recovery_routes_publisher_to_original_journal_without_server_call(self):
        backend = coordinator.Backend.__new__(coordinator.Backend)
        backend.root, backend.tx, backend.config = PACKAGE, Path('C:/fixture-transaction'), {}
        @contextlib.contextmanager
        def bridge(root, tx, config, read_only):
            self.assertEqual(root, PACKAGE)
            self.assertEqual(tx, backend.tx)
            self.assertTrue(read_only)
            yield Path('C:/reviewed-bridge/publication')
        with patch.object(coordinator, 'shadowseer_recovery', return_value=True), patch.object(recovery, 'publication_bridge', bridge), patch.object(coordinator, 'publication_transaction', return_value=backend.tx), patch.object(coordinator.subprocess, 'run') as run:
            backend.publication('preflight')
        command = run.call_args.args[0]
        self.assertEqual(command[-1], str(backend.tx))
        self.assertIn('preflight', command)
        self.assertFalse(any('cloud_transport' in item for item in command))


if __name__ == '__main__':
    unittest.main()
