"""Wallpaper grouping: sharp on all / some / none of the connected screens, for many screen sizes."""
import unittest
from types import SimpleNamespace

import i18n
import live_desktop

App = live_desktop.App


def app_with(screens, size):
    """A stand-in for App with the given screens [(w, h)] and every file of the given size."""
    stub = SimpleNamespace(monitors={"s%d" % i: {"w": w, "h": h} for i, (w, h) in enumerate(screens)})
    stub.media_size = lambda path: size
    return stub


class Sharpness(unittest.TestCase):
    CASES = [
        # screens, file size, expected group
        ([(1920, 1080)], (1920, 1080), "all"),
        ([(1920, 1080)], (1280, 720), "low"),
        ([(2560, 1440)], (3840, 2160), "all"),
        ([(3840, 2160)], (2560, 1440), "low"),
        ([(1366, 768)], (1920, 1080), "all"),
        ([(1920, 1080), (2560, 1440)], (1920, 1080), "some"),
        ([(1920, 1080), (2560, 1440)], (2560, 1440), "all"),
        ([(1920, 1080), (2560, 1440)], (1280, 720), "low"),
        ([(1080, 1920)], (1920, 1080), "low"),            # portrait screen, landscape file
        ([(1920, 1080), (1920, 1080), (3440, 1440)], (2560, 1440), "some"),
        ([(5120, 1440)], (3840, 2160), "low"),             # super ultrawide
    ]

    def test_cases(self):
        for screens, size, expected in self.CASES:
            with self.subTest(screens=screens, size=size):
                self.assertEqual(App.sharpness(app_with(screens, size), "x.mp4"), expected)


class GroupTitles(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("en")

    def test_one_screen_names_its_size(self):
        titles = App.group_titles(app_with([(2560, 1440)], (0, 0)))
        self.assertIn("2560×1440", titles["all"])
        self.assertEqual(titles["some"], "")

    def test_several_screens(self):
        titles = App.group_titles(app_with([(1920, 1080), (2560, 1440)], (0, 0)))
        self.assertTrue(all(titles[g] for g in ("all", "some", "low")))

    def test_turkish(self):
        i18n.set_language("tr")
        titles = App.group_titles(app_with([(1920, 1080)], (0, 0)))
        self.assertIn("1920×1080", titles["all"])
        self.assertNotEqual(titles["all"], "Sharp on your screen (1920×1080)")


if __name__ == "__main__":
    unittest.main()
