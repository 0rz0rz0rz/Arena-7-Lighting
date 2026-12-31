"""Vividness in sampler.py, on the numpy and the plain-Python path."""

import colorsys
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "arena-7-lighting-app"))

import sampler  # noqa: E402

W, H = 640, 360


def screen(background, accent=None, share=0.0):
    """One color with a block of another in the middle of the right half."""
    wide = int(W / 2 * share * 4)
    left = W * 3 // 4 - wide // 2
    plain = bytes(background) * W
    mixed = bytes(background) * left + bytes(accent or background) * wide + bytes(background) * (W - left - wide)
    return plain * (H * 3 // 8) + mixed * (H // 4) + plain * (H - H * 3 // 8 - H // 4)


class VividTests(unittest.TestCase):
    def each_path(self):
        for np in {id(m): m for m in (sampler.np, None)}.values():
            with self.subTest("numpy" if np else "plain Python"), patch.object(sampler, "np", np):
                yield

    def right(self, picture, vivid):
        return sampler.measure_pair(picture, W, H, vivid=vivid)[1]

    def test_zero_is_the_plain_color(self):
        for _ in self.each_path():
            self.assertEqual(self.right(screen((90, 95, 100), (255, 100, 0), 0.05), 0.0), [90.0, 95.0, 100.0])

    def test_a_small_colorful_area_counts_and_only_on_its_side(self):
        for _ in self.each_path():
            left, right = sampler.measure_pair(screen((60, 60, 60), (255, 100, 0), 0.05), W, H, vivid=1.0)
            self.assertGreater(right[0], 2 * right[2])
            self.assertEqual(left[0], left[2])

    def test_grey_and_black_stay_grey_and_black(self):
        for _ in self.each_path():
            self.assertEqual(self.right(screen((0, 0, 0)), 1.0), [0.0, 0.0, 0.0])
            self.assertEqual(self.right(screen((120, 120, 120)), 1.0), [120.0, 120.0, 120.0])

    def test_hue_and_brightness_are_kept(self):
        for _ in self.each_path():
            color = self.right(screen((100, 110, 130)), 1.0)
            self.assertAlmostEqual(max(color), 130, delta=1)
            self.assertLess(min(color), 60)
            self.assertAlmostEqual(colorsys.rgb_to_hsv(*color)[0], colorsys.rgb_to_hsv(100, 110, 130)[0], delta=0.01)

    def test_no_jump_while_a_colorful_area_grows(self):
        for _ in self.each_path():
            colors = [self.right(screen((60, 60, 60), (255, 100, 0), i / 200), 1.0) for i in range(0, 40)]
            jumps = [max(abs(a - b) for a, b in zip(x, y)) for x, y in zip(colors[4:], colors[5:])]
            self.assertLess(max(jumps), 20)

    def test_a_still_screen_is_read_again_after_a_change(self):
        class Capture:
            def __init__(self):
                self.first = True

            def grab(self, _timeout):
                fresh, self.first = self.first, False
                return (screen((60, 60, 60), (255, 100, 0), 0.05), W, H, (0, 1, 2)) if fresh else None

            def close(self):
                pass

        real = sampler.measure_pair
        with patch.object(sampler.wlcapture, "WaylandCapture", Capture), patch.object(sampler.sys, "stderr"), \
                patch.object(sampler, "measure_pair", lambda p, w, h, _bpp, rgb, vivid: real(p, w, h, 3, rgb, vivid)):
            source = sampler.Screen()
            plain = [source.sample({"alpha": 1.0}, 0) for _ in range(2)]
            vivid = source.sample({"alpha": 1.0, "vivid": 1.0}, 0)
        self.assertEqual(plain[0], plain[1])
        self.assertNotEqual(plain[1][1], vivid[1])


if __name__ == "__main__":
    unittest.main()
