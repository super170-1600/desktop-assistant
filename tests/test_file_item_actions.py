import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from desktop_assistant.main_window import DesktopAssistant
from desktop_assistant.services.shell_file_service import ShellFileResult


class ActionHarness:
    app_at = DesktopAssistant.app_at
    app_operation_context = DesktopAssistant.app_operation_context
    is_managed_app_path = DesktopAssistant.is_managed_app_path
    move_app_out_of_box = DesktopAssistant.move_app_out_of_box
    open_target = DesktopAssistant.open_target
    record_shell_operation = DesktopAssistant.record_shell_operation
    recycle_app_item = DesktopAssistant.recycle_app_item
    refresh_after_file_action = DesktopAssistant.refresh_after_file_action
    remove_app_index_from_config = DesktopAssistant.remove_app_index_from_config
    rename_app_item = DesktopAssistant.rename_app_item
    show_shell_result = DesktopAssistant.show_shell_result


def make_harness(config, shell_service=None):
    harness = ActionHarness()
    harness.config = config
    harness.current_box_index = 0
    harness.undo_stack = []
    harness.file_transaction_service = SimpleNamespace(journal=None)
    harness.shell_file_service = shell_service or Mock()
    harness.remember_state = DesktopAssistant.remember_state.__get__(harness, ActionHarness)
    harness.update_desktop_status = Mock()
    harness.show_box = Mock()
    harness.refresh_container_windows = Mock()
    harness.refresh_file_sync_watches = Mock()
    return harness


class FileItemActionTests(unittest.TestCase):
    def test_open_target_uses_unified_shell_service(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "doc.txt"
            path.write_text("x", encoding="utf-8")
            service = Mock()
            service.open_path.return_value = ShellFileResult(True, "open", source_path=str(path))
            harness = make_harness({"boxes": []}, service)
            harness.show_shell_result = Mock(return_value=True)

            harness.open_target(str(path))

            service.open_path.assert_called_once_with(path)
            harness.show_shell_result.assert_called_once()

    def test_rename_updates_config_after_shell_success(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            old_path = Path(temp_dir) / "old.txt"
            new_path = Path(temp_dir) / "new.txt"
            old_path.write_text("x", encoding="utf-8")
            app = {"name": "old", "path": str(old_path)}
            config = {"boxes": [{"id": "box-1", "name": "Box", "apps": [app]}]}
            service = Mock()
            service.rename_path.return_value = ShellFileResult(True, "rename", str(old_path), str(new_path))
            service.journal_entry.return_value = {"kind": "rename"}
            harness = make_harness(config, service)
            harness.show_shell_result = Mock(return_value=True)
            harness.record_shell_operation = Mock()
            harness.refresh_after_file_action = Mock()

            with (
                patch("desktop_assistant.main_window.ask_text", return_value=("new.txt", True)),
                patch("desktop_assistant.main_window.save_config", return_value=True) as save_config,
            ):
                harness.rename_app_item(0, 0)

            service.rename_path.assert_called_once_with(old_path, "new.txt")
            self.assertEqual(config["boxes"][0]["apps"][0]["path"], str(new_path))
            self.assertEqual(config["boxes"][0]["apps"][0]["name"], "new")
            save_config.assert_called_once_with(config)
            harness.record_shell_operation.assert_called_once()
            harness.refresh_after_file_action.assert_called_once()

    def test_remove_reference_deletes_only_config_index(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "ref.txt"
            source.write_text("x", encoding="utf-8")
            config = {"boxes": [{"id": "box-1", "name": "Box", "apps": [{"kind": "reference", "name": "ref", "path": str(source)}]}]}
            service = Mock()
            harness = make_harness(config, service)
            harness.record_shell_operation = Mock()
            harness.refresh_after_file_action = Mock()

            with (
                patch("desktop_assistant.main_window.ask_confirmation", return_value=True),
                patch("desktop_assistant.main_window.save_config", return_value=True),
            ):
                harness.move_app_out_of_box(0, 0)

            service.move_out.assert_not_called()
            self.assertTrue(source.exists())
            self.assertEqual(config["boxes"][0]["apps"], [])
            harness.record_shell_operation.assert_called_once()

    def test_managed_move_out_moves_file_before_removing_config(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            storage = Path(temp_dir) / "storage"
            target_dir = Path(temp_dir) / "target"
            storage.mkdir()
            target_dir.mkdir()
            source = storage / "managed.txt"
            source.write_text("x", encoding="utf-8")
            app = {"name": "managed", "path": str(source)}
            config = {"boxes": [{"id": "box-1", "name": "Box", "apps": [app]}]}
            service = Mock()
            service.move_out.return_value = ShellFileResult(True, "move_out", str(source), str(target_dir / "managed.txt"))
            harness = make_harness(config, service)
            harness.record_shell_operation = Mock()
            harness.refresh_after_file_action = Mock()

            with (
                patch("desktop_assistant.main_window.storage_dirs", return_value=[storage]),
                patch("desktop_assistant.main_window.QFileDialog.getExistingDirectory", return_value=str(target_dir)),
                patch("desktop_assistant.main_window.save_config", return_value=True),
            ):
                harness.move_app_out_of_box(0, 0)

            service.move_out.assert_called_once_with(str(source), str(target_dir))
            self.assertEqual(config["boxes"][0]["apps"], [])

    def test_managed_move_out_failure_keeps_config_index(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            storage = Path(temp_dir) / "storage"
            target_dir = Path(temp_dir) / "target"
            storage.mkdir()
            target_dir.mkdir()
            source = storage / "managed.txt"
            source.write_text("x", encoding="utf-8")
            app = {"name": "managed", "path": str(source)}
            config = {"boxes": [{"id": "box-1", "name": "Box", "apps": [app]}]}
            service = Mock()
            service.move_out.return_value = ShellFileResult(False, "move_out", str(source), "", "移出失败", "move_failed")
            harness = make_harness(config, service)
            harness.record_shell_operation = Mock()
            harness.show_shell_result = Mock(return_value=False)

            with (
                patch("desktop_assistant.main_window.storage_dirs", return_value=[storage]),
                patch("desktop_assistant.main_window.QFileDialog.getExistingDirectory", return_value=str(target_dir)),
            ):
                harness.move_app_out_of_box(0, 0)

            self.assertEqual(config["boxes"][0]["apps"], [app])
            harness.record_shell_operation.assert_called_once()

    def test_recycle_success_removes_config_index(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "delete.txt"
            source.write_text("x", encoding="utf-8")
            config = {"boxes": [{"id": "box-1", "name": "Box", "apps": [{"name": "delete", "path": str(source)}]}]}
            service = Mock()
            service.move_to_recycle_bin.return_value = ShellFileResult(True, "recycle", str(source))
            harness = make_harness(config, service)
            harness.record_shell_operation = Mock()
            harness.refresh_after_file_action = Mock()

            with (
                patch("desktop_assistant.main_window.ask_confirmation", return_value=True),
                patch("desktop_assistant.main_window.save_config", return_value=True),
            ):
                harness.recycle_app_item(0, 0)

            service.move_to_recycle_bin.assert_called_once_with(str(source))
            self.assertEqual(config["boxes"][0]["apps"], [])
            harness.record_shell_operation.assert_called_once()

    def test_recycle_failure_keeps_config_index(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "delete.txt"
            source.write_text("x", encoding="utf-8")
            app = {"name": "delete", "path": str(source)}
            config = {"boxes": [{"id": "box-1", "name": "Box", "apps": [app]}]}
            service = Mock()
            service.move_to_recycle_bin.return_value = ShellFileResult(False, "recycle", str(source), "", "删除失败", "recycle_failed")
            harness = make_harness(config, service)
            harness.record_shell_operation = Mock()
            harness.show_shell_result = Mock(return_value=False)

            with patch("desktop_assistant.main_window.ask_confirmation", return_value=True):
                harness.recycle_app_item(0, 0)

            self.assertEqual(config["boxes"][0]["apps"], [app])
            harness.record_shell_operation.assert_called_once()


if __name__ == "__main__":
    unittest.main()
