"""Reading the monitor's capabilities string, and the pages built from it."""
import unittest

import config
import controls
from display import parse_capabilities


class Parse(unittest.TestCase):
    def test_codes_and_values(self):
        self.assertEqual(parse_capabilities("(prot(monitor)vcp(10 12 14(04 05) 60(0F 11 12)))"),
                         {0x10: None, 0x12: None, 0x14: (4, 5), 0x60: (15, 17, 18)})

    def test_codes_without_spaces(self):
        self.assertEqual(parse_capabilities("vcp(1012 87AC)"), {0x10: None, 0x12: None, 0x87: None, 0xAC: None})

    def test_lower_case_and_nested_text_after(self):
        caps = parse_capabilities("(vcp(10 60(0f 11)) mccs_ver(2.1))")
        self.assertEqual(caps, {0x10: None, 0x60: (15, 17)})

    def test_unreadable(self):
        self.assertIsNone(parse_capabilities(None))
        self.assertIsNone(parse_capabilities(""))
        self.assertIsNone(parse_capabilities("(prot(monitor))"))


class Pages(unittest.TestCase):
    def tearDown(self):
        controls.set_monitor("", None)

    def build(self, model, caps_text):
        controls.set_monitor(model, parse_capabilities(caps_text))
        cfg, _problem = config.load()
        return {page.key: [c.key for c in page.controls] for page in controls.pages(cfg)}

    def test_only_reported_settings_show(self):
        pages = self.build("ABC1234", "vcp(10 12 60(0F 11))")
        shown = {key for keys in pages.values() for key in keys}
        self.assertIn("brightness", shown)
        self.assertIn("input", shown)
        for missing in ("red", "volume", "sharpness", "language"):
            self.assertNotIn(missing, shown)

    def test_inputs_come_from_the_monitor(self):
        controls.set_monitor("ABC1234", parse_capabilities("vcp(10 60(0F 10 11 12))"))
        names = [i["name"] for i in controls.caps_inputs()]
        self.assertEqual(names, ["DisplayPort 1", "DisplayPort 2", "HDMI 1", "HDMI 2"])

    def test_one_input_of_a_kind_has_no_number(self):
        controls.set_monitor("ABC1234", parse_capabilities("vcp(10 60(0F 11))"))
        self.assertEqual([i["name"] for i in controls.caps_inputs()], ["DisplayPort", "HDMI"])

    def test_unknown_capabilities_try_everything(self):
        pages = self.build("ABC1234", None)
        shown = {key for keys in pages.values() for key in keys}
        self.assertTrue({"brightness", "contrast", "red", "volume"} <= shown)

    def test_set_monitor_reports_a_change(self):
        caps = parse_capabilities("vcp(10)")
        self.assertTrue(controls.set_monitor("ABC1234", caps))
        self.assertFalse(controls.set_monitor("ABC1234", caps))
        self.assertTrue(controls.set_monitor("XYZ9999", caps))


if __name__ == "__main__":
    unittest.main()
