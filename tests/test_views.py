import datetime as dt
import sys
import unittest
from PIL import Image

if sys.platform == 'win32':
    from limites_ia import views

@unittest.skipUnless(sys.platform == 'win32', 'Motor Win32')
class ViewContracts(unittest.TestCase):
    def test_banked_resets_ignore_automatic_windows_and_stale_counts(self):
        rows = [
            {'account': {'name': 'Claude', 'type': 'claude'}, 'data': {
                '5h': {'resets_at': 101}, 'week': {'resets_at': 300}}},
            {'account': {'name': 'Codex', 'type': 'codex_live'}, 'data': {
                '5h': {'resets_at': 900}, 'week': {'resets_at': 1200}}},
        ]
        self.assertEqual(views.banked_resets(rows, 100),
                         ('—', [('Claude', 'Consultar en Claude → Uso', '—'), ('Codex', 'Saldo no informado', '—')]))

    def test_banked_resets_count_unknown_details_without_counting_expired(self):
        from limites_ia.live import _banked_resets
        summary = _banked_resets({"rateLimitResetCredits": {
            "availableCount": 3,
            "credits": [
                {"id": "expired", "status": "available", "expiresAt": 99},
                {"id": "on-time", "status": "available", "expiresAt": None,
                 "resetType": "codexRateLimits"},
                {"id": "on-time", "status": "available", "expiresAt": None},
                {"id": "used", "status": "redeemed", "expiresAt": 200},
            ],
        }})
        account = {"name": "Codex", "type": "codex_live"}
        label, lines = views.banked_resets([{"account": account, "data": {"banked_resets": summary}}], 100)
        self.assertEqual(label, "2")
        self.assertIn(("Codex", "Reset de límites de Codex", "Sin vencimiento"), lines)
        self.assertIn(("Codex", "1 sin detalle de tipo o vencimiento", "—"), lines)

    def test_unknown_account_balance_still_has_a_button(self):
        rows = [{'account': {'name': 'Codex', 'type': 'codex_live'}, 'data': {}},
                {'account': {'name': 'Claude', 'type': 'claude'}, 'data': {}}]
        controls = {}
        _, hits, _ = views.panel(rows, views.theme('oscuro'), 1, 100, None, controls=controls)
        self.assertEqual({key for key in hits if key.startswith('resets:')}, {'resets:0', 'resets:1'})
        self.assertEqual(controls['resets:0'][1].keywords['count'], '—')

    def test_reset_next_day_is_unambiguous(self):
        now=dt.datetime(2026,11,28,23,30).timestamp()
        reset=dt.datetime(2026,11,29,1,30).timestamp()
        text=views.left_text({'resets_at':reset},'5h',now)
        self.assertIn('2h 00m',text)
        self.assertIn('29/11 01:30',text)

    def test_missing_reset_does_not_invent_time(self):
        self.assertEqual(views.left_text({},'week',0),'7 d móvil')
        self.assertEqual(views.left_text({},'5h',0),'sin uso')

    def test_backdrop_does_not_cover_shadow_margin(self):
        foreground=Image.new('RGBA',(80,80),(10,20,30,100))
        background=Image.new('RGBA',(80,80),(100,110,120,255))
        result=views.with_backdrop(foreground,background,10,8)
        self.assertEqual(result.getpixel((0,0)),foreground.getpixel((0,0)))
        self.assertEqual(result.getpixel((40,40))[3],255)

if __name__ == '__main__':
    unittest.main()
