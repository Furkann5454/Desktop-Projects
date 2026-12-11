"""The app's window opens in English and in Turkish (needs a graphical session)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HAS_DISPLAY = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def open_window(language):
    with tempfile.TemporaryDirectory() as home:
        env = dict(os.environ, XDG_CONFIG_HOME=os.path.join(home, "config"),
                   XDG_CACHE_HOME=os.path.join(home, "cache"), XDG_DATA_HOME=os.path.join(home, "data"))
        out = subprocess.run([sys.executable, os.path.join(HERE, "window_check.py"), language],
                             env=env, capture_output=True, text=True, timeout=60)
    shown = json.loads(out.stdout.strip().splitlines()[-1]) if out.stdout.strip() else {}
    if out.returncode or "title" not in shown:   # crashed, or no window within 30 s
        raise AssertionError("the window did not open:\n" + out.stderr[-2000:])
    return shown


@unittest.skipUnless(HAS_DISPLAY, "needs a graphical session")
class Window(unittest.TestCase):
    def test_english(self):
        shown = open_window("en")
        self.assertEqual(shown["title"], "Live Desktop")
        self.assertIn("Wallpaper", shown["texts"])

    def test_turkish(self):
        shown = open_window("tr")
        self.assertEqual(shown["title"], "Canlı Masaüstü")
        self.assertIn("Duvar kâğıdı", shown["texts"])
        self.assertNotIn("Wallpaper", shown["texts"])


if __name__ == "__main__":
    unittest.main()
