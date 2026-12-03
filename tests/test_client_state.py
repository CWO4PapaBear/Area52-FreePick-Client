import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'tools/deployment'))
import client_state


class ClientStateTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, AREA52_CLIENT_STATE_FILE='/probe', AREA52_CLIENT_STATE_NONCE='nonce'))
        self.enterContext(patch.object(client_state.time, 'time', return_value=100))
        self.sleep = self.enterContext(patch.object(client_state.time, 'sleep'))

    def state(self, **changes):
        state = dict(nonce='nonce', checked_at_ms=100000, closed=True)
        state.update(changes)
        return json.dumps(state)

    def test_transient_replacement_race_recovers(self):
        with patch.object(Path, 'read_text', side_effect=[FileNotFoundError(), PermissionError(), '{', self.state()]):
            client_state.ensure_closed()
        self.assertEqual(self.sleep.call_count, 3)

    def test_missing_probe_fails_closed(self):
        with patch.object(Path, 'read_text', side_effect=FileNotFoundError()) as read:
            with self.assertRaisesRegex(RuntimeError, 'unavailable'):
                client_state.ensure_closed()
        self.assertEqual(read.call_count, 5)

    def test_invalid_freshness_identity_and_open_client_rejected(self):
        for changes in [dict(checked_at_ms=96000), dict(checked_at_ms=102000), dict(nonce='other'), dict(closed=False)]:
            with self.subTest(changes=changes), patch.object(Path, 'read_text', return_value=self.state(**changes)):
                with self.assertRaises(RuntimeError):
                    client_state.ensure_closed()
        self.sleep.assert_not_called()

    def test_retry_does_not_accept_stale_snapshot(self):
        with patch.object(Path, 'read_text', side_effect=[FileNotFoundError(), self.state(checked_at_ms=96000)]):
            with self.assertRaisesRegex(RuntimeError, 'stale'):
                client_state.ensure_closed()

    def test_incomplete_environment_rejected(self):
        with patch.dict(os.environ, AREA52_CLIENT_STATE_NONCE=''):
            with self.assertRaisesRegex(RuntimeError, 'Incomplete'):
                client_state.ensure_closed()
