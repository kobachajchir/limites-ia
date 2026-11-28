import datetime as dt
import sys
import unittest
from PIL import Image

if sys.platform == 'win32':
    from limites_ia import views

@unittest.skipUnless(sys.platform == 'win32', 'Motor Win32')
class ViewContracts(unittest.TestCase):
    def test_reset_list_uses_only_known_future_windows(self):
        rows = [
            {'account': {'name': 'Claude'}, 'data': {
                '5h': {'resets_at': 101}, 'week': {'resets_at': 300}}},
            {'account': {'name': 'Codex'}, 'data': {
                '5h': {'resets_at': 90}, 'week': {'resets_at': None}}},
        ]
        self.assertEqual(views.next_resets(rows, 100),
                         [(101, 'Claude', '5 horas'), (300, 'Claude', 'Semanal')])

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
