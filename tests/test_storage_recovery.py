import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop_assistant import storage


class StorageRecoveryTests(unittest.TestCase):
    def test_unassigned_storage_items_go_to_recovery_box_when_other_is_removed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            warehouse = root / "warehouse"
            warehouse.mkdir()
            hidden_file = warehouse / "important.docx"
            hidden_file.write_text("important", encoding="utf-8")

            config = {
                "removed_default_boxes": ["其他"],
                "boxes": [{"name": "项目文件", "apps": []}],
            }

            with (
                patch.object(storage, "SHORTCUT_STORAGE_DIR", warehouse),
                patch.object(storage, "LEGACY_SHORTCUT_STORAGE_DIR", root / "legacy"),
                patch.object(storage, "desktop_dirs", return_value=[]),
            ):
                boxes = storage.scan_desktop_apps(config["boxes"], config)

            recovery = next(box for box in boxes if box["name"] == storage.RECOVERY_BOX_NAME)
            self.assertEqual([str(hidden_file)], [app["path"] for app in recovery["apps"]])

    def test_unindexed_storage_items_reports_only_unknown_top_level_items(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            warehouse = Path(temp_dir)
            known = warehouse / "known.txt"
            unknown = warehouse / "unknown.txt"
            known.write_text("known", encoding="utf-8")
            unknown.write_text("unknown", encoding="utf-8")
            config = {"boxes": [{"name": "项目", "apps": [{"name": "known", "path": str(known)}]}]}

            with (
                patch.object(storage, "SHORTCUT_STORAGE_DIR", warehouse),
                patch.object(storage, "LEGACY_SHORTCUT_STORAGE_DIR", warehouse / "legacy"),
            ):
                result = storage.unindexed_storage_items(config)

            self.assertEqual([unknown], result)

    def test_missing_indexed_items_ignores_shell_entries(self):
        missing_path = str(Path(tempfile.gettempdir()) / "definitely-missing-desktop-assistant-file")
        config = {
            "boxes": [
                {
                    "name": "项目",
                    "apps": [
                        {"name": "missing", "path": missing_path},
                        {"name": "computer", "path": "shell:MyComputerFolder", "kind": "shell"},
                    ],
                }
            ]
        }

        self.assertEqual(["missing"], [item["name"] for item in storage.missing_indexed_items(config)])

    def test_visible_and_legacy_storage_are_both_scanned(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            visible = root / "Desktop" / "桌面助手收纳"
            legacy = root / ".desktop-assistant-shortcuts"
            visible.mkdir(parents=True)
            legacy.mkdir()
            visible_file = visible / "visible.txt"
            legacy_file = legacy / "legacy.txt"
            visible_file.write_text("visible", encoding="utf-8")
            legacy_file.write_text("legacy", encoding="utf-8")

            with (
                patch.object(storage, "SHORTCUT_STORAGE_DIR", visible),
                patch.object(storage, "LEGACY_SHORTCUT_STORAGE_DIR", legacy),
                patch.object(storage, "desktop_dirs", return_value=[]),
            ):
                boxes = storage.scan_desktop_apps([], {"removed_default_boxes": ["其他"]})

            recovery = next(box for box in boxes if box["name"] == storage.RECOVERY_BOX_NAME)
            self.assertEqual(
                {str(visible_file), str(legacy_file)},
                {app["path"] for app in recovery["apps"]},
            )

    def test_rewrite_indexed_path_prefix_preserves_folder_children(self):
        source = Path("C:/old/project")
        target = Path("C:/Desktop/桌面助手收纳/project")
        config = {
            "boxes": [
                {
                    "name": "项目",
                    "apps": [
                        {"name": "project", "path": str(source)},
                        {"name": "child", "path": str(source / "docs" / "readme.txt")},
                    ],
                }
            ]
        }

        changed = storage.rewrite_indexed_path_prefix(config, source, target)

        self.assertEqual(2, changed)
        self.assertEqual(str(target), config["boxes"][0]["apps"][0]["path"])
        self.assertEqual(
            str(target / "docs" / "readme.txt"),
            config["boxes"][0]["apps"][1]["path"],
        )


if __name__ == "__main__":
    unittest.main()
