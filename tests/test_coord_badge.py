import sys
import unittest
from unittest.mock import patch

from PIL import Image, ImageChops, ImageDraw

if sys.platform == "win32":
    from limites_ia import coord_views, coordinator, views


@unittest.skipUnless(sys.platform == "win32", "Motor Win32")
class CoordinatorBadgeTests(unittest.TestCase):
    def test_logos_with_unequal_file_margins_share_one_visible_extent(self):
        small_mark = Image.new("RGBA", (100, 100))
        large_mark = Image.new("RGBA", (100, 100))
        ImageDraw.Draw(small_mark).rectangle((35, 35, 65, 65), fill="white")
        ImageDraw.Draw(large_mark).rectangle((5, 5, 95, 95), fill="white")
        coord_views._logo_mask.cache_clear()
        self.addCleanup(coord_views._logo_mask.cache_clear)
        with patch("limites_ia.ui.load_logo", side_effect=[small_mark, large_mark]):
            left, right = [coord_views._logo_mask(agent, 32) for agent in ("claude", "codex")]
        self.assertEqual(left.getbbox(), (0, 0, 32, 32))
        self.assertEqual(right.getbbox(), left.getbbox())

    def test_active_glow_moves_down_and_right_without_filling_the_gap(self):
        theme = views.theme("win11")
        state = coordinator.State(True, "auto", active=1)
        image, bounds, glow = coord_views.attach_pill(
            Image.new("RGBA", (100, 38)), theme, 1.3, state, "horizontal")
        static = image.crop(bounds)
        earlier, later = [coord_views.activity_frame(image, bounds, glow, phase).crop(bounds)
                          for phase in (.22, .78)]
        self.assertLess(glow.start[1], glow.end[1])
        change = [ImageChops.difference(static.convert("RGB"), frame.convert("RGB")).getbbox()
                  for frame in (earlier, later)]
        self.assertGreater(change[1][0]+change[1][2], change[0][0]+change[0][2])
        self.assertGreater(change[1][1]+change[1][3], change[0][1]+change[0][3])
        alpha = static.getchannel("A")
        gap = [(x, y) for y in range(10, 27) for x in range(10, 27) if alpha.getpixel((x, y)) == 0]
        self.assertGreater(len(gap), 8)
        self.assertTrue(all(frame.getpixel(point)[3] == 0 for frame in (earlier, later) for point in gap))

    def test_opaque_badge_fills_the_gap_with_the_theme_background(self):
        state = coordinator.State(True, "off")
        blank = Image.new("RGBA", (100, 38))
        transparent, box, _ = coord_views.attach_pill(blank, views.theme("win11"), 1.3, state, "horizontal")
        theme = views.theme("oscuro")
        opaque, _, _ = coord_views.attach_pill(blank, theme, 1.3, state, "horizontal")
        transparent, opaque = transparent.crop(box), opaque.crop(box)
        points = [(x, y) for y in range(10, 27) for x in range(10, 27)
                  if transparent.getpixel((x, y))[3] == 0]
        self.assertTrue(points)
        self.assertTrue(all(opaque.getpixel(point) == (*theme["pill_bg"][:3], 255) for point in points))
