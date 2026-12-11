"""Hotkey text: GNOME accelerators and the names shown in the panel."""
import sys
import unittest

import hotkeys_linux


class Linux(unittest.TestCase):
    def test_accel(self):
        self.assertEqual(hotkeys_linux.accel("ctrl+alt+up"), "<Control><Alt>Up")
        self.assertEqual(hotkeys_linux.accel("Ctrl + Alt + P"), "<Control><Alt>p")
        self.assertIsNone(hotkeys_linux.accel("ctrl+alt"))
        self.assertIsNone(hotkeys_linux.accel("ctrl+nokey"))

    def test_pretty(self):
        self.assertEqual(hotkeys_linux.pretty("ctrl+alt+down"), "Ctrl+Alt+↓")

    def test_default_hotkeys_are_valid(self):
        import config
        for name, combo in config.DEFAULTS["hotkeys"].items():
            with self.subTest(name=name):
                self.assertIsNotNone(hotkeys_linux.accel(combo))


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class Windows(unittest.TestCase):
    def test_parse(self):
        import hotkeys
        self.assertIsNotNone(hotkeys.parse("ctrl+alt+up"))
        self.assertIsNone(hotkeys.parse("ctrl+alt"))


if __name__ == "__main__":
    unittest.main()
