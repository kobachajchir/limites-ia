import json
import tempfile
import unittest
from pathlib import Path

from limites_ia import coord_models as models


class ModelPreferencesTests(unittest.TestCase):
    def test_codex_catalog_uses_visible_models_and_their_real_efforts(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'models_cache.json'
            path.write_text(json.dumps({'models': [
                {'slug': 'example-visible', 'visibility': 'list', 'supported_reasoning_levels': [
                    None, {'effort': 'medium'}, {'effort': 'ultra'}, {'effort': 'not-an-effort'},
                ]},
                {'slug': 'example-hidden', 'visibility': 'hide'},
            ]}), encoding='utf-8')
            catalog = models.codex_catalog(temp)
        self.assertEqual(catalog, {'example-visible': ('medium', 'ultra')})
        self.assertEqual(models.levels_for('codex', 'example-visible', catalog), ('medium', 'ultra'))

    def test_provider_overrides_do_not_change_another_provider(self):
        self.assertEqual(models.effort_args('codex', 'xhigh'), ['-c', 'model_reasoning_effort="xhigh"'])
        self.assertEqual(models.effort_args('claude', 'high'), ['--effort', 'high'])
        self.assertEqual(models.effort_args('codex', ''), [])
        self.assertEqual(models.effort_args('gemini-cli', 'high'), [])
        self.assertEqual(models.effort_args('handoff', 'high'), [])

    def test_available_levels_follow_model_capabilities(self):
        catalog = models.catalog_for('claude')
        self.assertIn('max', models.levels_for('claude', 'opus', catalog))
        self.assertNotIn('xhigh', models.levels_for('claude', 'claude-sonnet-4-6', catalog))
        self.assertEqual(models.levels_for('claude', 'claude-haiku-4-5', catalog), ())
        self.assertEqual(models.levels_for('gemini-cli', 'flash', models.catalog_for('gemini-cli')), ())
