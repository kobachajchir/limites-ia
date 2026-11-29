import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from limites_ia import coord_expression as expr, coordinator


class ExpressionTests(unittest.TestCase):
    def test_level_changes_budget_and_rule(self):
        low, high = expr.guide({"expressiveness": 1}), expr.guide({"expressiveness": 5})
        self.assertIn("1/5 (Mínima)", low)
        self.assertIn("5/5 (Exhaustiva)", high)
        self.assertIn("~%d palabras" % expr.LEVELS[5][1], high)
        self.assertGreater(len(high), len(low))

    def test_ui_profile_asks_for_every_layout_element(self):
        text = expr.guide({"brief_profile": "ui", "expressiveness": 4})
        for must in ("Jerarquía", "Estados", "Accesibilidad", "esquema ASCII"):
            self.assertIn(must, text)

    def test_version_changes_only_when_the_rules_change(self):
        base = {"expressiveness": 3, "brief_profile": "general"}
        same = dict(base, watch=True)                      # otra opción no cambia las pautas
        self.assertEqual(expr.version(base), expr.version(same))
        self.assertNotEqual(expr.version(base), expr.version(dict(base, expressiveness=4)))
        self.assertNotEqual(expr.version(base), expr.version(dict(base, brief_profile="ui")))
        self.assertIn(expr.version(base), expr.guide(base))
        for level in range(1, 6):                          # descripción corta para la barra
            self.assertIn(str(expr.LEVELS[level][1]), expr.LEVEL_DETAIL[level])

    def test_custom_profiles_and_invalid_values(self):
        cfg = {"profiles": {"mio": {"label": "Mío", "instructions": "Usá ejemplos."}}, "brief_profile": "mio",
               "expressiveness": 99}
        self.assertEqual(expr.level_of(cfg), 5)
        self.assertEqual(expr.profile_of(cfg), "mio")
        self.assertIn("Usá ejemplos.", expr.guide(cfg))
        self.assertEqual(expr.profile_of({"brief_profile": "no-existe"}), expr.DEFAULT_PROFILE)

    def test_change_builds_validated_cli_arguments(self):
        calls = []

        def fake_run(argv, **_kw):
            calls.append(argv[2:])
            return type("R", (), {"returncode": 0})()
        with patch("subprocess.run", fake_run):
            coordinator.change("coord.py", expression=(4, "ui"))
            coordinator.change("coord.py", new_profile=("mio", "Mío", "Texto"))
        self.assertEqual(calls[0], ["config", "--expresividad", "4", "--perfil", "ui"])
        self.assertEqual(calls[1][:3], ["perfil", "add", "mio"])
        for bad in ((9, None), (None, "Con Espacios"), (None, None)):
            with self.assertRaises(ValueError):
                coordinator.change("coord.py", expression=bad)

    def test_state_reads_expression_from_config(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "config.json"
            cfg.write_text(json.dumps({"expressiveness": 2, "brief_profile": "fix"}), encoding="utf-8")
            st = coordinator.read_state(None, [], config_path=cfg)
        self.assertEqual((st.expressiveness, st.brief_profile, st.brief_label), (2, "fix", "Corrección de bug"))


class CodexWorkspaceDedupTests(unittest.TestCase):
    """Una sesión creada en Personal que siguió en Business no debe crear una segunda fila 'team'."""

    def test_session_with_other_plan_goes_to_the_live_owner(self):
        from limites_ia import core, live
        with tempfile.TemporaryDirectory() as d:
            sess = Path(d) / "sessions"
            sess.mkdir()
            line = lambda plan: json.dumps({"timestamp": "2026-11-28T20:00:00Z", "type": "event_msg", "payload": {
                "type": "token_count", "rate_limits": {"limit_id": "codex", "plan_type": plan,
                                                       "primary": {"used_percent": 50, "window_minutes": 300},
                                                       "secondary": {"used_percent": 50, "window_minutes": 10080}}}})
            meta = json.dumps({"type": "session_meta", "payload": {"creator_account_id": "PERSONAL"}})
            (sess / "a.jsonl").write_text("\n".join([meta, line("plus"), line("team")]) + "\n", encoding="utf-8")
            state = {"codex_ws": {"PERSONAL": {"plan": "team", "ts": 0, "win": {}},          # contaminado
                                  "BUSINESS": {"plan": "team", "live_plan": "team", "ts": 0, "win": {}}}}
            with patch.object(live, "_load_state", return_value=state), patch.object(live, "_save_state"), \
                    patch.object(live, "codex_rate_limits", return_value=(None, None, "x")):
                rows = live.codex_workspaces_rows({"name": "Codex", "codex_homes": [d]})
        names = [sub["name"] for sub, _ in rows]
        self.assertEqual(len(names), len(set(names)), names)
        self.assertEqual(sorted(n.split("(")[-1] for n in names), ["plus)", "team)"])
        _ = core


if __name__ == "__main__":
    unittest.main()
