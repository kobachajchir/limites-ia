import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from limites_ia import coord_expression as expr, coordinator


class SuggestionTests(unittest.TestCase):
    def test_suggests_profile_from_the_task(self):
        cases = {
            "Hacé la pantalla de login con un formulario y un botón": "ui",
            "Agregá un endpoint REST que lea la base de datos": "backend",
            "Importá el CSV y exportá un Excel con estadísticas": "datos",
            "Actualizá el README y el CHANGELOG": "docs",
            "Hay un error: la app hace crash al abrir": "fix",
            "Mové el programa a otra carpeta": "general",
        }
        for text, expected in cases.items():
            self.assertEqual(expr.suggest(text)[0], expected, text)

    def test_bug_wins_ties_and_accents_do_not_matter(self):
        self.assertEqual(expr.suggest("corregí el botón")[0], "fix")
        self.assertEqual(expr.suggest("DISEÑO de la PANTALLA")[0], "ui")

    def test_custom_profile_keywords(self):
        cfg = {"profiles": {"cad": {"label": "CAD", "instructions": "Cotas en mm.", "keywords": ["inventor", "pieza*"]}}}
        self.assertEqual(expr.suggest("modelá la pieza en Inventor", cfg)[0], "cad")

    def test_auto_is_default_and_accepts_any_profile_version(self):
        cfg = {"expressiveness": 4}
        self.assertEqual(expr.profile_of(cfg), expr.AUTO)
        pid, why = expr.effective(cfg, task="rediseñá el panel con animaciones")
        self.assertEqual(pid, "ui")
        self.assertIn("panel", why)
        valid = expr.valid_versions(cfg)
        self.assertEqual(valid[expr.version(cfg, "ui")], "ui")
        fixed = dict(cfg, brief_profile="docs")
        self.assertEqual(set(expr.valid_versions(fixed).values()), {"docs"})
        self.assertEqual(expr.effective(fixed, task="rediseñá el panel")[0], "docs")  # fijo manda; se sugiere aparte
        self.assertEqual(expr.choices(cfg)[0], (expr.AUTO, expr.AUTO_LABEL))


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
                rows = live.codex_workspaces_rows({"name": "Codex", "codex_homes": [d]},
                                                 now=core._iso_ts("2026-11-28T20:01:00Z"))
        names = [sub["name"] for sub, _ in rows]
        self.assertEqual(len(names), len(set(names)), names)
        self.assertEqual(sorted(n.split("(")[-1] for n in names), ["plus)", "team)"])


if __name__ == "__main__":
    unittest.main()
