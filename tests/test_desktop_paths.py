import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop_assistant import storage


class DesktopPathTests(unittest.TestCase):
    def test_onedrive_desktop_is_preferred_over_fallback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            home = root / "home"
            fallback = home / "Desktop"
            onedrive = root / "OneDrive"
            redirected = onedrive / "Desktop"
            fallback.mkdir(parents=True)
            redirected.mkdir(parents=True)

            with (
                patch.object(storage, "windows_known_desktop_dir", return_value=None),
                patch.object(storage.Path, "home", return_value=home),
                patch.dict(storage.os.environ, {"OneDrive": str(onedrive)}, clear=True),
            ):
                selected = storage.preferred_desktop_dir()
                desktops = storage.desktop_dirs()

        self.assertEqual(redirected, selected)
        self.assertEqual(redirected, desktops[0])
        self.assertIn(fallback, desktops)

    def test_missing_desktop_falls_back_to_user_desktop_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            home = Path(temp_dir) / "home"

            with (
                patch.object(storage, "windows_known_desktop_dir", return_value=None),
                patch.object(storage.Path, "home", return_value=home),
                patch.dict(storage.os.environ, {}, clear=True),
            ):
                selected = storage.preferred_desktop_dir()

        self.assertEqual(home / "Desktop", selected)


if __name__ == "__main__":
    unittest.main()
