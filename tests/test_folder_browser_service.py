import tempfile
import unittest
from pathlib import Path

from desktop_assistant.services.folder_browser_service import format_file_size, list_folder_entries


class FolderBrowserServiceTests(unittest.TestCase):
    def test_lists_direct_children_with_folders_first(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "z-folder").mkdir()
            (root / "a-folder").mkdir()
            (root / "b.txt").write_text("1234", encoding="utf-8")
            (root / "a.txt").write_text("12", encoding="utf-8")
            (root / "z-folder" / "nested.txt").write_text("nested", encoding="utf-8")

            entries, truncated = list_folder_entries(root)

        self.assertFalse(truncated)
        self.assertEqual(
            ["a-folder", "z-folder", "a.txt", "b.txt"],
            [entry["name"] for entry in entries],
        )
        self.assertEqual(4, entries[-1]["size"])
        self.assertNotIn("nested.txt", [entry["name"] for entry in entries])

    def test_limit_prevents_large_folder_from_filling_ui(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            for index in range(5):
                (root / f"{index}.txt").touch()

            entries, truncated = list_folder_entries(root, limit=3)

        self.assertTrue(truncated)
        self.assertEqual(3, len(entries))

    def test_file_size_formatting(self):
        self.assertEqual("12 B", format_file_size(12))
        self.assertEqual("2.0 KB", format_file_size(2048))
        self.assertEqual("", format_file_size(None))


if __name__ == "__main__":
    unittest.main()
