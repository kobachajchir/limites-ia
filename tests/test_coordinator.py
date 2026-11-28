import json
import os
import tempfile
import unittest
from pathlib import Path

from limites_ia import coordinator as coord


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = self.root / "config.json"
        self.config.write_text(json.dumps(dict(mode="on", thinker="claude", executor="codex")))

    def run_metadata(self, key, **values):
        path = self.root / ".coord" / key
        path.mkdir(parents=True)
        meta = dict(agent="codex", role="execute", **values)
        (path / "meta.json").write_text(json.dumps(meta))
        return path

    def test_running_override_shows_actual_agent_and_dead_process_is_interrupt(self):
        running = self.run_metadata("active", status="running", pid=os.getpid())
        meta = running / "meta.json"
        data = json.loads(meta.read_text())
        meta.write_text(json.dumps(dict(data, agent="gemini-cli")))
        self.run_metadata("stopped", status="running", pid=2)
        state = coord.read_state(Path("coord.py"), [self.root], self.config, lambda pid: pid == os.getpid())
        self.assertEqual(state.active, 1)
        self.assertEqual(state.pair, ("claude", "gemini-cli"))
        self.assertEqual([run.status for run in state.runs], ["running", "interrupted"])

    def test_handoff_report_and_waiting_have_no_animation(self):
        path = self.run_metadata("completed", status="waiting_handoff")
        (path / "report.json").write_text(json.dumps(dict(status="partial")))
        self.run_metadata("waiting", status="waiting_handoff")
        state = coord.read_state(Path("coord.py"), [self.root], self.config)
        self.assertEqual(state.active, 0)
        self.assertEqual({run.status for run in state.runs}, {"waiting_handoff", "partial"})

    def test_real_process_probe(self):
        self.assertTrue(coord._process_alive(os.getpid()))

    def test_reads_only_configured_projects(self):
        self.run_metadata("unwatched", status="running", pid=os.getpid())
        state = coord.read_state(Path("coord.py"), [], self.config)
        self.assertEqual(state.mode, "on")
        self.assertEqual(state.active, 0)
        self.assertFalse(state.runs)
