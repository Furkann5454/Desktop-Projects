"""Every text the app shows has a Turkish translation with the same placeholders."""
import ast
import glob
import os
import re
import unittest

import i18n
import live_desktop
import theme

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
TR = i18n.TRANSLATIONS["tr"]


def literal_texts():
    """Texts written as _("...") in the code."""
    found = set()
    for path in glob.glob(os.path.join(APP, "*.py")):
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "_" and node.args
                    and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                found.add(node.args[0].value)
    return found


def table_texts():
    """Texts in tables that the code passes to _() through a variable."""
    return ({name for _k, name in live_desktop.FIT_NAMES}
            | {name for _k, name, _lo, _hi in live_desktop.EFFECT_ROWS}
            | {name for name, _s in live_desktop.INTERVALS}
            | set(live_desktop.KINDS.values())
            | {mode[0] for mode in live_desktop.MODES}
            | set(theme.COLOR_KEYS.values()))


class Turkish(unittest.TestCase):
    def test_every_text_is_translated(self):
        missing = sorted(t for t in literal_texts() | table_texts() if t not in TR)
        self.assertEqual(missing, [])

    def test_placeholders_match(self):
        pattern = re.compile(r"\{[^}]*\}|%[sd]")
        wrong = [k for k, v in TR.items() if sorted(pattern.findall(k)) != sorted(pattern.findall(v))]
        self.assertEqual(wrong, [])

    def test_no_empty_translation(self):
        self.assertEqual([k for k, v in TR.items() if not v.strip()], [])

    def test_unknown_language_falls_back_to_english(self):
        try:
            i18n.set_language("xx")
            self.assertEqual(i18n._("Settings"), "Settings")
            i18n.set_language("tr")
            self.assertEqual(i18n._("Settings"), TR["Settings"])
        finally:
            i18n.set_language("en")


if __name__ == "__main__":
    unittest.main()
