import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop_assistant.main_window import DesktopAssistant
from desktop_assistant.services.file_transaction_service import FileTransactionService


class UndoHarness:
    undo_last_change = DesktopAssistant.undo_last_change
    bind_config_services = DesktopAssistant.bind_config_services

    def __init__(self, config, snapshot, service):
        self.config = config
        self.undo_stack = [snapshot]
        self.file_transaction_service = service
        self.current_box_index = 0

    def update_layout_lock_button(self):
        pass

    def update_desktop_status(self):
        pass

    def show_box(self, _index):
        pass

    def rebuild_container_windows(self):
        pass

    def refresh_file_sync_watches(self):
        pass


class MainWindowUndoTests(unittest.TestCase):
    def test_undo_restores_file_and_config_together(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "Desktop" / "important.txt"
            target = root / "warehouse" / "important.txt"
            source.parent.mkdir()
            source.write_text("important", encoding="utf-8")
            service = FileTransactionService()
            operation = service.transfer(source, target, move=True)
            original_config = {"boxes": [{"name": "项目", "apps": []}]}
            current_config = {
                "boxes": [{"name": "项目", "apps": [{"name": "important", "path": str(target)}]}]
            }
            snapshot = {
                "label": "收纳桌面项目",
                "config": original_config,
                "current_box_index": 0,
                "file_operations": [operation],
            }
            harness = UndoHarness(current_config, snapshot, service)

            with (
                patch("desktop_assistant.main_window.save_config"),
                patch("desktop_assistant.main_window.show_info"),
            ):
                harness.undo_last_change()

            self.assertTrue(source.exists())
            self.assertFalse(target.exists())
            self.assertEqual(original_config, harness.config)
            self.assertIs(harness.config, harness.layout_service.config)
            self.assertEqual([], harness.undo_stack)

    def test_group_preflight_prevents_partial_undo(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            service = FileTransactionService()
            operations = []
            for name in ("one.txt", "two.txt"):
                source = root / "Desktop" / name
                target = root / "warehouse" / name
                source.parent.mkdir(exist_ok=True)
                source.write_text(name, encoding="utf-8")
                operations.append(service.transfer(source, target, move=True))

            changed_target = Path(operations[0]["target"])
            changed_target.write_text("changed", encoding="utf-8")
            snapshot = {
                "label": "批量收纳",
                "config": {"boxes": []},
                "current_box_index": 0,
                "file_operations": operations,
            }
            harness = UndoHarness({"boxes": [{"name": "项目"}]}, snapshot, service)

            with patch("desktop_assistant.main_window.show_warning"):
                harness.undo_last_change()

            self.assertTrue(Path(operations[0]["target"]).exists())
            self.assertTrue(Path(operations[1]["target"]).exists())
            self.assertFalse(Path(operations[0]["source"]).exists())
            self.assertFalse(Path(operations[1]["source"]).exists())
            self.assertEqual(1, len(harness.undo_stack))


if __name__ == "__main__":
    unittest.main()
