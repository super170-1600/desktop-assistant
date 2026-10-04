import json
import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from desktop_assistant import storage
from desktop_assistant.main_window import DesktopAssistant
from desktop_assistant.services.layout_service import LayoutService


class LayoutHarness:
    apply_layout_snapshot = DesktopAssistant.apply_layout_snapshot

    def __init__(self, config):
        self.config = config
        self.layout_service = LayoutService(self.config)
        self.undo_stack = []
        self.current_box_index = 0
        self.control_collapsed = False

    def remember_state(self, label, file_operations=None):
        self.undo_stack.append({"label": label, "config": deepcopy(self.config)})

    def apply_control_collapsed(self, collapsed, save=False):
        self.control_collapsed = collapsed

    def update_layout_lock_button(self):
        pass

    def restore_window_position(self):
        pass

    def update_desktop_status(self):
        pass

    def rebuild_box_buttons(self):
        pass

    def rebuild_container_windows(self):
        pass

    def show_box(self, _index):
        pass

    def refresh_file_sync_watches(self):
        pass


class ConfigMigrationTests(unittest.TestCase):
    def test_obsolete_system_virtual_items_are_removed(self):
        config = {
            "boxes": [
                {
                    "name": "工具",
                    "apps": [
                        {"name": "此电脑", "path": "shell:MyComputerFolder", "kind": "shell"},
                        {"name": "文档", "path": r"C:\Users\me\document.txt"},
                    ],
                }
            ]
        }

        normalized, changed = storage.normalize_config(config)

        self.assertTrue(changed)
        self.assertEqual(["文档"], [app["name"] for app in normalized["boxes"][0]["apps"]])

    def test_removed_task_and_pet_modules_are_dropped_from_legacy_config(self):
        normalized, changed = storage.normalize_config(
            {
                "boxes": [],
                "tasks": {"2026-06-15": [{"text": "旧任务"}]},
                "recent_tasks": [{"text": "旧备忘"}],
                "pet": {"visible": True},
                "features": {"tasks_enabled": True, "pet_enabled": True},
            }
        )

        self.assertTrue(changed)
        for key in ("tasks", "recent_tasks", "pet", "features"):
            self.assertNotIn(key, normalized)

    def test_v1_layout_migration_removes_file_index_data(self):
        current_boxes = [
            {
                "name": "项目",
                "apps": [{"name": "current", "path": "C:/current.txt"}],
            }
        ]
        config = {
            "boxes": deepcopy(current_boxes),
            "removed_default_boxes": ["其他"],
            "saved_layout": {
                "name": "旧布局",
                "boxes": [{"name": "项目", "apps": [{"name": "old", "path": "C:/old.txt"}]}],
                "removed_default_boxes": [],
                "pet": {"visible": False},
                "window": {"width": 500},
                "containers": {"0": {"x": 10}},
                "container_groups": [],
                "layout_locked": True,
            },
            "saved_layouts": [
                {
                    "name": "历史布局",
                    "boxes": [{"name": "项目", "apps": []}],
                    "window": {"width": 600},
                }
            ],
        }

        normalized, changed = storage.normalize_config(config)

        self.assertTrue(changed)
        self.assertEqual(storage.CONFIG_SCHEMA_VERSION, normalized["schema_version"])
        self.assertEqual("C:/current.txt", normalized["boxes"][0]["apps"][0]["path"])
        self.assertNotIn("boxes", normalized["saved_layout"])
        self.assertNotIn("removed_default_boxes", normalized["saved_layout"])
        self.assertNotIn("pet", normalized["saved_layout"])
        self.assertNotIn("boxes", normalized["saved_layouts"][0])
        self.assertIn("id", normalized["boxes"][0])
        self.assertIn("id", normalized["boxes"][0]["apps"][0])

    def test_legacy_layout_can_rescue_empty_boxes_before_layout_is_stripped(self):
        rescued_boxes = [
            {
                "name": "项目",
                "apps": [{"name": "rescued", "path": "C:/rescued.txt"}],
            }
        ]
        config = {
            "boxes": [],
            "saved_layout": {
                "name": "旧布局",
                "boxes": deepcopy(rescued_boxes),
                "window": {"width": 500},
            },
        }

        self.assertTrue(storage.restore_missing_boxes(config))
        normalized, _changed = storage.normalize_config(config)

        self.assertEqual("C:/rescued.txt", normalized["boxes"][0]["apps"][0]["path"])
        self.assertNotIn("boxes", normalized["saved_layout"])

    def test_applying_legacy_layout_never_changes_current_boxes(self):
        current_boxes = [
            {
                "id": "box-current",
                "name": "项目",
                "apps": [{"id": "app-current", "name": "current", "path": "C:/current.txt"}],
            }
        ]
        config = {
            "schema_version": storage.CONFIG_SCHEMA_VERSION,
            "boxes": deepcopy(current_boxes),
            "removed_default_boxes": ["其他"],
            "window": {"width": 400},
            "control_panel": {},
            "containers": {},
            "container_groups": [],
        }
        legacy_layout = {
            "name": "危险旧布局",
            "boxes": [{"name": "项目", "apps": [{"name": "old", "path": "C:/old.txt"}]}],
            "removed_default_boxes": [],
            "window": {"width": 900},
            "containers": {"0": {"x": 30}},
        }
        harness = LayoutHarness(config)

        with (
            patch("desktop_assistant.main_window.save_config", return_value=True),
            patch("desktop_assistant.main_window.show_info"),
        ):
            harness.apply_layout_snapshot(legacy_layout)

        self.assertEqual(current_boxes, harness.config["boxes"])
        self.assertEqual(["其他"], harness.config["removed_default_boxes"])
        self.assertEqual(900, harness.config["window"]["width"])

    def test_corrupt_primary_config_recovers_and_migrates_backup(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config_path = root / "config.json"
            backup_path = root / "backup.json"
            backup_dir = root / "backups"
            config_path.write_text("{broken", encoding="utf-8")
            backup_path.write_text(
                json.dumps(
                    {
                        "boxes": [
                            {
                                "name": "项目",
                                "apps": [{"name": "safe", "path": "C:/safe.txt"}],
                            }
                        ],
                        "saved_layout": {
                            "name": "旧布局",
                            "boxes": [{"name": "旧", "apps": []}],
                            "window": {"width": 700},
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            with (
                patch.object(storage, "CONFIG_PATH", config_path),
                patch.object(storage, "CONFIG_BACKUP_PATH", backup_path),
                patch.object(storage, "CONFIG_BACKUP_DIR", backup_dir),
                patch.object(storage, "shortcut_scan_dirs", return_value=[]),
            ):
                config = storage.load_config()

            self.assertEqual(storage.CONFIG_SCHEMA_VERSION, config["schema_version"])
            self.assertEqual("C:/safe.txt", config["boxes"][0]["apps"][0]["path"])
            self.assertNotIn("boxes", config["saved_layout"])
            self.assertTrue(config["boxes"][0]["id"])
            self.assertTrue(config["boxes"][0]["apps"][0]["id"])

    def test_save_failure_calls_registered_error_handler(self):
        messages = []
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            impossible_path = root / "directory-as-config"
            impossible_path.mkdir()
            with (
                patch.object(storage, "CONFIG_PATH", impossible_path),
                patch.object(storage, "CONFIG_BACKUP_PATH", root / "backup.json"),
                patch.object(storage, "CONFIG_BACKUP_DIR", root / "backups"),
            ):
                storage.set_save_error_handler(messages.append)
                try:
                    result = storage.save_config({"boxes": []})
                finally:
                    storage.set_save_error_handler(None)

        self.assertFalse(result)
        self.assertEqual(1, len(messages))

    def test_backup_archive_is_throttled_within_one_minute(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config_path = root / "config.json"
            backup_path = root / "backup.json"
            backup_dir = root / "backups"
            backup_dir.mkdir()
            first = {"boxes": [{"name": "项目", "apps": [{"name": "one", "path": "C:/one"}]}]}
            second = {"boxes": [{"name": "项目", "apps": [{"name": "two", "path": "C:/two"}]}]}
            config_path.write_text(json.dumps(second), encoding="utf-8")
            latest_archive = backup_dir / "desktop_app_boxes-20260101-000000-000000.json"
            latest_archive.write_text(json.dumps(first), encoding="utf-8")
            now = latest_archive.stat().st_mtime
            os.utime(latest_archive, (now, now))

            with (
                patch.object(storage, "CONFIG_PATH", config_path),
                patch.object(storage, "CONFIG_BACKUP_PATH", backup_path),
                patch.object(storage, "CONFIG_BACKUP_DIR", backup_dir),
            ):
                storage.backup_existing_config()

            self.assertEqual(1, len(list(backup_dir.glob("desktop_app_boxes-*.json"))))
            self.assertEqual(config_path.read_bytes(), backup_path.read_bytes())


if __name__ == "__main__":
    unittest.main()
