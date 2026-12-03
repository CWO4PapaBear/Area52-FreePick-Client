from test_development_activation import DevelopmentTests, dev
from unittest.mock import patch


class ServerDBCTests(DevelopmentTests):
    def fixture(self):
        path = self.root / 'Spell.dbc'
        path.write_bytes(b'fixture')
        self.package['artifacts'].append(dict(path=path.name, sha256=dev.digest(path)))
        item = dict(name=path.name, artifact=path.name, before_sha256=dev.digest(path))
        self.package['server_dbc_overrides'] = [item]
        return item, path

    def test_scoped_override_validation(self):
        item, path = self.fixture()
        dev.validate(self.package, self.root)
        item['name'] = 'Extensions.dll'
        with self.assertRaisesRegex(RuntimeError, 'Unapproved server DBC'):
            dev.validate(self.package, self.root)
        item['name'] = path.name
        self.package['server_dbc_overrides'].append(item.copy())
        with self.assertRaisesRegex(RuntimeError, 'Invalid server DBC artifact'):
            dev.validate(self.package, self.root)

    def test_mount_replaces_exact_override_readonly(self):
        item, path = self.fixture()
        self.current['Mounts'].append(dict(Type='bind', Source='/prior/Spell.dbc', Destination='/data/dbc/Spell.dbc', RW=True))
        args = dev.create_args(self.current, self.root / 'worldserver', [item], self.root)
        joined = ' '.join(args)
        self.assertIn(str(path) + ':/data/dbc/Spell.dbc:ro', joined)
        self.assertNotIn('/prior/Spell.dbc', joined)
        self.assertEqual(joined.count(':/data/dbc/Spell.dbc:'), 1)
        self.assertIn('/data:/data:ro', joined)
        self.assertEqual(self.current['Mounts'][-1]['Source'], '/prior/Spell.dbc')

    def test_parent_mount_fallback_and_baseline_drift(self):
        item, path = self.fixture()
        self.current['Mounts'].append(dict(Type='bind', Source=str(self.root), Destination='/data/dbc', RW=False))
        dev.check_server_dbcs(self.current, self.package)
        path.write_bytes(b'drift')
        with self.assertRaisesRegex(RuntimeError, 'Server DBC baseline drift'):
            dev.check_server_dbcs(self.current, self.package)
        args = dev.create_args(self.current, self.root / 'worldserver', [item], self.root)
        self.assertIn(str(path) + ':/data/dbc/Spell.dbc:ro', args)

    def test_no_override_keeps_existing_behavior(self):
        before = dev.create_args(self.current, self.root / 'worldserver')
        self.assertEqual(before, dev.create_args(self.current, self.root / 'worldserver', [], self.root))
        with patch.object(dev, 'digest', side_effect=AssertionError('unexpected read')):
            dev.check_server_dbcs(self.current, self.package)
