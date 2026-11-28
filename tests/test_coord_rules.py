import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from limites_ia import coord_rules


class GlobalModeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = self.root / 'config.json'
        self.specs = {}
        for agent in ('claude', 'codex', 'antigravity', 'gemini'):
            path = self.root / agent
            self.specs[agent] = {'global_dir': str(path / 'skills'), 'rules_file': str(path / 'rules.md')}
            if agent != 'gemini':
                installed = path / 'skills' / 'coordinador' / 'SKILL.md'
                installed.parent.mkdir(parents=True)
                installed.touch()
        self.specs['antigravity']['rules_frontmatter'] = '---\ntrigger: always_on\n---\n'

    def apply(self, mode):
        return coord_rules.apply_mode(mode, self.specs, self.specs.__getitem__, str, self.config)

    def test_mode_written_for_all_installed_agents_without_erasing_other_rules(self):
        path = Path(self.specs['codex']['rules_file'])
        prefix = b'\xef\xbb\xbf# Mis reglas\r\n\r\n'
        suffix = b'\r\n\r\nInstruccion personal\r\n'
        path.write_bytes(prefix + (coord_rules.START+'\r\nModo viejo\r\n'+coord_rules.END).encode() + suffix)
        for mode in ('auto', 'on', 'off'):
            self.apply(mode)
            content = path.read_bytes()
            self.assertTrue(content.startswith(prefix))
            self.assertTrue(content.endswith(suffix))
            self.assertEqual(content.count(coord_rules.START.encode()), 1)
            self.assertIn(coord_rules.RULES[mode].splitlines()[0], path.read_text(encoding='utf-8-sig'))
            self.assertEqual(json.loads(self.config.read_text())['mode'], mode)
            antigravity = Path(self.specs['antigravity']['rules_file']).read_text(encoding='utf-8')
            self.assertTrue(antigravity.startswith('---\ntrigger: always_on\n---\n'))
            self.assertIn(coord_rules.RULES[mode], antigravity)
            self.assertFalse(Path(self.specs['gemini']['rules_file']).exists())
        self.assertEqual(self.apply('off'), [])

    def test_write_failure_leaves_old_config_and_agent_rules(self):
        self.apply('auto')
        snapshots = {Path(spec['rules_file']): Path(spec['rules_file']).read_bytes()
                     for agent, spec in self.specs.items() if agent != 'gemini'}
        original_write = coord_rules._write
        def fail_one(path, data):
            if path == Path(self.specs['codex']['rules_file']):
                raise PermissionError("prueba")
            original_write(path, data)
        with patch.object(coord_rules, '_write', side_effect=fail_one):
            with self.assertRaises(PermissionError):
                self.apply('off')
        self.assertEqual(json.loads(self.config.read_text())['mode'], 'auto')
        self.assertEqual({path: path.read_bytes() for path in snapshots}, snapshots)
