"""Version comparison and picking this app's release from GitHub's release list."""
import io
import json
import unittest
from unittest import mock

import update


class Newer(unittest.TestCase):
    def test_compares_numbers_not_text(self):
        self.assertTrue(update.newer("0.10", "0.9"))
        self.assertTrue(update.newer("1.0", "0.9"))
        self.assertTrue(update.newer("0.1.1", "0.1"))

    def test_same_or_older_is_not_newer(self):
        self.assertFalse(update.newer("0.1", "0.1"))
        self.assertFalse(update.newer("0.1", "0.2"))

    def test_bad_version_is_not_newer(self):
        self.assertFalse(update.newer("abc", "0.1"))
        self.assertFalse(update.newer("0.2", ""))


class Latest(unittest.TestCase):
    def _latest(self, releases):
        body = io.BytesIO(json.dumps(releases).encode())
        with mock.patch("urllib.request.urlopen", return_value=body):
            return update.latest()

    def test_takes_the_first_release_of_this_app(self):
        releases = [
            {"tag_name": "monitorosd-v2.0", "draft": False, "prerelease": False, "html_url": "a"},
            {"tag_name": "live-desktop-v0.3", "draft": True, "prerelease": False, "html_url": "b"},
            {"tag_name": "live-desktop-v0.2", "draft": False, "prerelease": True, "html_url": "c"},
            {"tag_name": "live-desktop-v0.1", "draft": False, "prerelease": False, "html_url": "d"},
        ]
        self.assertEqual(self._latest(releases), ("0.1", "d"))

    def test_no_release_raises(self):
        with self.assertRaises(IndexError):
            self._latest([])


class Version(unittest.TestCase):
    def test_version_file_is_a_number(self):
        self.assertTrue(all(part.isdigit() for part in update.VERSION.split(".")))


if __name__ == "__main__":
    unittest.main()
