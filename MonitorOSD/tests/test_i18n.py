"""Every text the app shows has a Turkish translation with the same placeholders."""
import ast
import glob
import os
import re
import unittest

import i18n

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def translated_texts():
    found = set()
    for path in glob.glob(os.path.join(ROOT, "*.py")) + glob.glob(os.path.join(ROOT, "*.pyw")):
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "t" and node.args
                    and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                found.add(node.args[0].value)
    return found | {p["name"] for p in __import__("config").DEFAULTS["profiles"]}


class Turkish(unittest.TestCase):
    def test_every_text_is_translated(self):
        self.assertEqual(sorted(translated_texts() - set(i18n.TR)), [])

    def test_no_unused_translation(self):
        self.assertEqual(sorted(set(i18n.TR) - translated_texts()), [])

    def test_placeholders_match(self):
        pattern = re.compile(r"%%|%0?\d*[sdX]")
        wrong = [k for k, v in i18n.TR.items() if pattern.findall(k) != pattern.findall(v)]
        self.assertEqual(wrong, [])

    def test_t_follows_the_language(self):
        saved = i18n.LANGUAGE
        try:
            i18n.LANGUAGE = "tr"
            self.assertEqual(i18n.t("Quit"), "Çıkış")
            self.assertEqual(i18n.t("not in the table"), "not in the table")
            i18n.LANGUAGE = "en"
            self.assertEqual(i18n.t("Quit"), "Quit")
        finally:
            i18n.LANGUAGE = saved


if __name__ == "__main__":
    unittest.main()
