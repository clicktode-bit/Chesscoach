"""Start-up helpers that do not need a window, and the settings added with them."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from coach import window
from coach.api import App, Router


class ProfileTest(unittest.TestCase):
    def test_a_profile_lives_under_profiles(self):
        with mock.patch.object(window, "default_data_dir", return_value=Path("C:/data")):
            self.assertEqual(window.profile_folder(" Anna "), Path("C:/data/profiles/Anna"))
            self.assertEqual(window.profile_folder("kid-2_b"), Path("C:/data/profiles/kid-2_b"))

    def test_names_cannot_climb_out_of_the_folder(self):
        for bad in ("", "..", "../x", "a/b", "a\\b", "x" * 31, " ", ".hidden", "C:"):
            with self.assertRaises(ValueError, msg=bad):
                window.profile_folder(bad)

    def test_data_and_profile_exclude_each_other(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            window.main(["--data", "x", "--profile", "y"])


class ColourBlindSettingTest(unittest.TestCase):
    def test_setting_is_saved_and_checked(self):
        with tempfile.TemporaryDirectory() as folder:
            app = App(Path(folder))
            try:
                router = Router(app)
                self.assertFalse(router.call("GET", "/api/state", None)[1]["settings"]["colorblind"])
                self.assertEqual(router.call("POST", "/api/settings", {"colorblind": True})[0], 200)
                self.assertTrue(router.call("GET", "/api/state", None)[1]["settings"]["colorblind"])
                self.assertEqual(router.call("POST", "/api/settings", {"colorblind": "yes"})[0], 400)
            finally:
                app.close()


if __name__ == "__main__":
    unittest.main()
