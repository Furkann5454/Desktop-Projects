"""Checks that need no keyboard, no OpenRGB and no window: translations, the
lists the window and the service share, the preview layouts, keyboard
detection from /proc/bus/input/devices, and the music mode's level."""
import ast
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import keyboard_rgb as window   # noqa: E402
import keyboard_rgbd as service   # noqa: E402


def tree(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return ast.parse(f.read())


def strings(node):
    """The plain strings an expression can give (both sides of `a if c else b`)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.IfExp):
        return strings(node.body) | strings(node.orelse)
    return set()


def shown_texts():
    """Every fixed text the window shows in its language."""
    found = set()
    for node in ast.walk(tree("keyboard_rgb.py")):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "tr" and node.args:
            found |= strings(node.args[0])
    for node in ast.walk(tree("keyboard_rgbd.py")):   # the service's info lines
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "attr", None) == "info":
            found |= strings(node.value)
    found |= {m[1] for m in window.MODES} | {m[2] for m in window.MODES}
    found |= {n for _, n in window.BACKDROPS} | {n for _, n in window.LAYOUTS}
    found |= {n for n, _ in window.SOLIDS} | {p[0] for p in window.PRESETS}
    found |= {title for title, _ in window.MODE_GROUPS} | {"Built-in keyboard"}
    return found - {""}


class Turkish(unittest.TestCase):
    def test_every_text_is_translated(self):
        # names that are the same in Turkish
        same = {"Neon", "Aurora"}
        missing = sorted(t for t in shown_texts() - same if t not in window.TR)
        self.assertEqual(missing, [])

    def test_translation_is_used(self):
        old = window.LANG
        window.LANG = "tr"
        try:
            self.assertEqual(window.tr("Static"), "Sabit")
            self.assertEqual(window.tr("Combo x12 · 80 wpm"), "Kombo x12 · 80 kelime/dk")
        finally:
            window.LANG = old
        self.assertEqual(window.tr("Static"), "Static")

    def test_windows_language_id(self):
        self.assertTrue(window.windows_turkish(0x041F))    # Turkish (Turkey)
        self.assertFalse(window.windows_turkish(0x0409))   # English (US)


class SharedLists(unittest.TestCase):
    """The window and the service must use the same keys."""

    def test_modes(self):
        self.assertEqual([m[0] for m in window.MODES], service.MODES)
        self.assertEqual(sum(n for _, n in window.MODE_GROUPS), len(window.MODES))

    def test_backgrounds_and_layouts(self):
        self.assertEqual([k for k, _ in window.BACKDROPS], list(service.BACKGROUNDS))
        self.assertEqual([k for k, _ in window.LAYOUTS], list(service.LAYOUTS))

    def test_default_state_is_valid(self):
        s = service.DEFAULT_STATE
        self.assertIn(s["mode"], service.MODES)
        for key in ("color", "color2", "default_color"):
            self.assertEqual(len(s[key]), 3)

    def test_colors(self):
        self.assertEqual(window.hex_to_rgb("#ff0078"), [255, 0, 120])
        self.assertEqual(window.rgb_hex([0, 200, 255]), "#00c8ff")


class Layouts(unittest.TestCase):
    def test_keys_do_not_overlap(self):
        for name, _ in window.LAYOUTS:
            keys, width = window.keyboard_layout(name)
            parts = []   # rectangles; the ISO Enter is 0.25 narrower in its lower row
            for label, code, x, y, w, h in keys:
                if label == "Enter" and h == 2:
                    parts += [(label, x, y, w, 1), (label, x + 0.25, y + 1, w - 0.25, 1)]
                else:
                    parts.append((label, x, y, w, h))
            e = 1e-6
            for i, a in enumerate(parts):
                self.assertLessEqual(a[1] + a[3], width + e, (name, a))
                for b in parts[i + 1:]:
                    if a[0] == b[0] == "Enter":   # the two halves of one key
                        continue
                    overlap = (a[1] < b[1] + b[3] - e and b[1] < a[1] + a[3] - e
                               and a[2] < b[2] + b[4] - e and b[2] < a[2] + a[4] - e)
                    self.assertFalse(overlap, (name, a, b))

    def test_each_key_code_once(self):
        for name, _ in window.LAYOUTS:
            codes = [k[1] for k in window.keyboard_layout(name)[0] if k[1]]
            self.assertEqual(len(codes), len(set(codes)), name)
            self.assertIn(30, codes)   # A

    def test_numpad(self):
        full, tkl = window.keyboard_layout("us")[0], window.keyboard_layout("us-tkl")[0]
        self.assertEqual(len(full) - len(tkl), 21)


DEVICES = """I: Bus=0011 Vendor=0001 Product=0001 Version=ab83
N: Name="AT Translated Set 2 keyboard"
S: Sysfs=/devices/platform/i8042/serio0/input/input3
H: Handlers=sysrq kbd event3 leds
B: KEY=402000000 3803078f800d001 feffffdfffefffff fffffffffffffffe

I: Bus=0003 Vendor=1a2c Product=8525 Version=0110
N: Name="USB Keyboard"
S: Sysfs=/devices/pci0000:00/usb1/1-2/input/input10
H: Handlers=sysrq kbd event10 leds
B: KEY=1000000000007 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe

I: Bus=0003 Vendor=1a2c Product=8525 Version=0110
N: Name="USB Keyboard System Control"
S: Sysfs=/devices/pci0000:00/usb1/1-2/input/input11
H: Handlers=kbd event11
B: KEY=4 0 0 0 0 0

I: Bus=0003 Vendor=046d Product=c08b Version=0111
N: Name="Gaming Mouse Keyboard"
S: Sysfs=/devices/pci0000:00/usb1/1-3/input/input12
H: Handlers=sysrq kbd mouse2 event12 leds
B: KEY=1000000000007 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe

I: Bus=0006 Vendor=0fac Product=0ade Version=0001
N: Name="keyd virtual keyboard"
S: Sysfs=/devices/virtual/input/input20
H: Handlers=sysrq kbd event20
B: KEY=1000000000007 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe
"""


class Keyboards(unittest.TestCase):
    def test_has_keys(self):
        self.assertTrue(service.has_keys("1 0", [64]))
        self.assertFalse(service.has_keys("1 0", [0, 65]))
        self.assertFalse(service.has_keys("", [30]))

    def test_find_keyboards(self):
        with mock.patch("builtins.open", mock.mock_open(read_data=DEVICES)):
            found = service.find_keyboards()
        # the laptop's keyboard and the USB keyboard (its two devices as one);
        # not the mouse with keys, not the virtual keyboard
        self.assertEqual(found, [("builtin", "Built-in keyboard", True),
                                 ("0003:1a2c:8525", "USB Keyboard", False)])

    def test_no_proc_file(self):
        with mock.patch("builtins.open", side_effect=OSError):
            self.assertEqual(service.find_keyboards(), [])


class Music(unittest.TestCase):
    def test_level_and_beat(self):
        a = service.Audio()
        for _ in range(30):
            a.feed(0.0)
        self.assertLess(a.level, 0.01)
        self.assertEqual(a.beat, 0.0)
        a.feed(0.5)   # a sudden rise after silence is a beat
        self.assertEqual(a.beat, 1.0)
        self.assertGreater(a.level, 0.9)

    def test_quiet_audio_still_shows(self):
        a = service.Audio()
        for _ in range(500):
            a.feed(0.02)
        self.assertGreater(a.level, 0.9)   # automatic gain


if __name__ == "__main__":
    unittest.main()
