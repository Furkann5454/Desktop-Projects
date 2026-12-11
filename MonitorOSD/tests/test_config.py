"""config.json: defaults, checks and the language setting."""
import json
import os
import unittest

import config


class Config(unittest.TestCase):
    def setUp(self):
        if os.path.exists(config.path()):
            os.unlink(config.path())

    def write(self, data):
        with open(config.path(), "w", encoding="utf-8") as fh:
            json.dump(data, fh)

    def test_first_start_creates_the_defaults(self):
        cfg, problem = config.load()
        self.assertIsNone(problem)
        self.assertTrue(os.path.exists(config.path()))
        self.assertEqual(cfg["language"], "auto")
        self.assertEqual(len(cfg["profiles"]), 3)

    def test_user_values_are_kept(self):
        self.write({"brightness_step": 5, "display_name": "Desk"})
        cfg, problem = config.load()
        self.assertIsNone(problem)
        self.assertEqual((cfg["brightness_step"], cfg["display_name"]), (5, "Desk"))

    def test_bad_values_fall_back_to_the_defaults(self):
        for bad in ({"brightness_step": 0}, {"laptop_side": "top"}, {"language": "de"},
                    {"inputs": [{"name": "PC"}]}, {"profiles": [{"name": "X", "brightness": 150}]}, []):
            with self.subTest(bad=bad):
                self.write(bad)
                cfg, problem = config.load()
                self.assertTrue(problem)
                self.assertEqual(cfg["brightness_step"], config.DEFAULTS["brightness_step"])

    def test_broken_json(self):
        with open(config.path(), "w") as fh:
            fh.write("{ not json")
        _cfg, problem = config.load()
        self.assertTrue(problem)

    def test_save_language_keeps_the_rest(self):
        self.write({"brightness_step": 7})
        self.assertTrue(config.save_language("tr"))
        with open(config.path(), encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual(saved, {"brightness_step": 7, "language": "tr"})

    def test_new_default_hotkeys_are_added(self):
        cfg, _ = config.load()
        cfg["hotkeys"] = {"brightness_up": "ctrl+alt+u"}
        keys = config.hotkeys(cfg)
        self.assertEqual(keys["brightness_up"], "ctrl+alt+u")
        self.assertIn("keep_input", keys)


if __name__ == "__main__":
    unittest.main()
