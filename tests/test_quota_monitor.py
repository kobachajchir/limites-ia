import copy
import tempfile
import time
import unittest
from unittest.mock import patch

from limites_ia import core, live, providers_api, quota_monitor


def reading(stamp, used, reset=None):
    return dict(core._empty('exacto'), updated_at=stamp, used_pct=used, resets_at=reset)


class QuotaMonitorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(core, 'CONFIG_DIR', temp.name))
        self.monitor = quota_monitor.QuotaMonitor()
        self.now = time.time()
        self.account = {'id': 'work', 'name': 'Codex Business', 'type': 'codex_live'}
        self.prefs = {'work': {'5h': {'low': True, 'renew': True, 'threshold': 24}}}
        self.notices = []

    def read(self, offset, data):
        row = {'account': self.account, 'data': {'5h': copy.deepcopy(data)}}
        self.monitor.consume([row], self.prefs, self.notify, self.now+offset)
        return row['data']['5h']

    def notify(self, title, message):
        self.notices.append((title, message))
        return True

    def test_failure_preserves_reading_and_duplicate_does_not_invent_sample(self):
        original = reading(self.now, 81, self.now+30)
        self.read(0, original)
        error = self.read(10, core._empty('error', 'Sin conexión'))
        self.assertEqual((error['used_pct'], error['updated_at'], error['problem']), (81, self.now, 'Sin conexión'))
        self.assertTrue(error['stale'])
        self.assertFalse(error.get('previous'))
        self.monitor.present({'account': self.account, 'data': {'5h': error}}, self.now+31)
        self.assertTrue(error['previous'])
        self.read(15, original)
        self.assertEqual(sum('values' in point for point in self.monitor.series['work']), 1)
        self.assertEqual(sum(bool(point.get('gap')) for point in self.monitor.series['work']), 1)
        current = self.read(20, reading(self.now+20, 82, self.now+30))
        self.assertNotIn('problem', current)

    def test_threshold_and_renewal_are_deduplicated_across_restart(self):
        self.read(0, reading(self.now, 77, self.now+30))
        self.assertEqual(self.notices, [('Codex Business', '5 h · Queda 23 %')])
        self.monitor = quota_monitor.QuotaMonitor()
        self.read(18, reading(self.now+18, 85, self.now+30))
        self.read(31, reading(self.now+31, 0, self.now+18031))
        self.read(32, reading(self.now+32, 1, self.now+18031))
        self.assertEqual(len(self.notices), 2)
        self.assertEqual(self.notices[-1][1], '5 h · Cuota renovada')
        self.assertEqual(sum(point.get('reset', False) for point in self.monitor.series['work']), 1)

    def test_expired_live_observation_keeps_original_number_and_timestamp(self):
        raw = live._window(78, self.now-10, self.now-20, core.H5, now=self.now)
        observed = self.read(0, raw)
        self.assertEqual(observed['used_pct'], 78)
        self.assertEqual(observed['resets_at'], self.now-10)
        self.assertTrue(observed['previous'])
        self.assertFalse(self.notices)

    def test_order_distinguishes_workspaces(self):
        rows = [{'account': {'id': 'codex', 'workspace_key': key}} for key in ('personal', 'business', 'other')]
        cfg = {'bar_favorites': ['codex/business'], 'bar_account_order': ['codex/other', 'codex/personal']}
        self.assertEqual([core.row_key(r['account']) for r in quota_monitor.ordered(rows, cfg)],
                         ['codex/business', 'codex/other', 'codex/personal'])

    def test_targeted_collection_calls_only_selected_workspace_profile(self):
        cfg = {'accounts': [{'id': 'codex', 'type': 'codex_workspaces'}, {'id': 'claude', 'type': 'claude_exact'}]}
        target = {'id': 'codex', 'type': 'codex_live', 'workspace_key': 'work', 'codex_home': 'home-work'}
        with patch.object(live, 'codex_workspaces_rows', return_value=[(target, {})]) as codex, \
                patch.object(live, 'claude_usage') as claude:
            result = core.collect(cfg, self.now, target=target)
        codex.assert_called_once_with(cfg['accounts'][0], self.now, workspace='work', only_home='home-work')
        claude.assert_not_called()
        self.assertEqual(core.row_key(result[0]['account']), 'codex/work')

    def test_retry_respects_provider_wait_even_when_forced(self):
        with patch.dict(providers_api._cache, clear=True), \
                patch.object(providers_api, '_read', side_effect=[(None, 'Limitado', 42), ({}, None, 0)]) as fetch:
            args = ('deepseek', 'https://api.deepseek.com/user/balance', 'fixture')
            self.assertEqual(providers_api._get(*args, self.now, False)[2], 'Limitado')
            self.assertEqual(providers_api._get(*args, self.now+41, True)[2], 'Limitado')
            self.assertEqual(fetch.call_count, 1)
            self.assertIsNone(providers_api._get(*args, self.now+42, True)[2])
            self.assertEqual(fetch.call_count, 2)
