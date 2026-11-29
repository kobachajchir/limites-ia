import os
import tempfile
import time
import unittest

from limites_ia import usage_ledger as ul


def rows(codex_live=None, **pcts):
    """pcts: clave -> (5h, sem). Claves 'claude', 'p' (Codex Personal), 'b' (Codex Business)."""
    out = []
    for key, (p5, pw) in pcts.items():
        if key == "claude":
            acc = {"type": "claude", "name": "Claude"}
        else:
            acc = {"type": "codex", "name": "Codex " + key, "workspace_key": key}
        live = key == codex_live or key == "claude"
        out.append({"account": acc, "data": {"5h": {"used_pct": p5, "source": "exacto" if live else "sesión",
                                                     "resets_at": None},
                                              "week": {"used_pct": pw, "resets_at": None}}})
    return out


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "h.jsonl")
        self.t0 = time.time() - 3600

    def tearDown(self):
        self.dir.cleanup()

    def test_delta_between_start_and_end(self):
        led = ul.Ledger(self.path)
        led.add(rows(codex_live="b", claude=(10, 40), b=(20, 5), p=(70, 70)), now=self.t0)
        led.add(rows(codex_live="b", claude=(13, 41), b=(27, 6), p=(70, 70)), now=self.t0 + 600)
        codex = led.consumption("codex", self.t0 + 10, self.t0 + 590)
        self.assertEqual([(i["clave"], i["5h"], i["w"]) for i in codex], [("codex:b", 7, 1)])  # sólo el activo
        claude = led.consumption("claude", self.t0 + 10, self.t0 + 590)
        self.assertEqual((claude[0]["5h"], claude[0]["w"]), (3, 1))
        self.assertEqual(ul.summary(codex, "5h"), "+7%")
        # se relee del archivo
        self.assertEqual(len(ul.Ledger(self.path).snaps), 2)

    def test_reset_in_the_middle_is_not_computed(self):
        led = ul.Ledger(self.path)
        first = rows(claude=(90, 50))
        first[0]["data"]["5h"]["resets_at"] = self.t0 + 300
        led.add(first, now=self.t0)
        led.add(rows(claude=(4, 52)), now=self.t0 + 600)
        item = led.consumption("claude", self.t0 + 10, self.t0 + 590)[0]
        self.assertIsNone(item["5h"])
        self.assertEqual(item["w"], 2)
        self.assertEqual(item["nota"], "reinició")

    def test_drop_without_reset_is_not_trusted(self):
        led = ul.Ledger(self.path)
        led.add(rows(claude=(50, 50)), now=self.t0)
        led.add(rows(claude=(10, 50)), now=self.t0 + 600)
        item = led.consumption("claude", self.t0, self.t0 + 600)[0]
        self.assertIsNone(item["5h"])
        self.assertEqual(ul.summary([item], "5h"), "reinició")

    def test_without_snapshots_there_is_no_data(self):
        led = ul.Ledger(self.path)
        self.assertEqual(led.consumption("claude", self.t0, self.t0 + 60), [])
        led.add(rows(claude=(1, 1)), now=self.t0 - 7200)                 # demasiado lejos (tolerancia)
        led.add(rows(claude=(2, 2)), now=self.t0 - 7100)
        self.assertEqual(led.consumption("claude", self.t0, self.t0 + 60), [])
        self.assertEqual(led.consumption("claude", None), [])

    def test_running_run_uses_the_latest_snapshot(self):
        led = ul.Ledger(self.path)
        now = time.time()
        led.add(rows(claude=(10, 10)), now=now - 120)
        led.add(rows(claude=(12, 10)), now=now - 5)
        item = led.consumption("claude", now - 100)[0]
        self.assertEqual((item["5h"], item["nota"]), (2, "en curso"))

    def test_fmt(self):
        self.assertEqual((ul.fmt(None), ul.fmt(0.2), ul.fmt(2.6)), ("—", "+0%", "+3%"))


if __name__ == "__main__":
    unittest.main()
