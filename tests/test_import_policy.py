import tempfile
import unittest
from pathlib import Path

from desktop_assistant.services.import_policy import (
    directory_exceeds_limits,
    reference_reason,
)


class ImportPolicyTests(unittest.TestCase):
    def test_folder_containing_application_is_kept_as_reference(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            programming = root / "programming"
            app_root = programming / "desktop-assistant"
            app_root.mkdir(parents=True)

            reason = reference_reason(
                programming,
                app_root=app_root,
                system_roots=[],
            )

            self.assertIn("桌面助手", reason)

    def test_large_directory_is_detected_with_early_limit(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            folder = Path(temp_dir) / "large"
            folder.mkdir()
            for index in range(3):
                (folder / f"{index}.txt").write_text("data", encoding="utf-8")

            self.assertTrue(
                directory_exceeds_limits(folder, file_limit=2, size_limit=1024)
            )
            self.assertIn(
                "超过",
                reference_reason(
                    folder,
                    app_root=Path(temp_dir) / "elsewhere",
                    system_roots=[],
                    file_limit=2,
                    size_limit=1024,
                ),
            )

    def test_protected_root_is_kept_as_reference(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            protected = Path(temp_dir) / "Windows"
            source = protected / "System32" / "drivers"
            source.mkdir(parents=True)

            reason = reference_reason(
                source,
                app_root=Path(temp_dir) / "app",
                system_roots=[protected],
            )

            self.assertIn("系统", reason)


if __name__ == "__main__":
    unittest.main()
