import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from desktop_assistant.services.shell_file_service import ShellFileService


class ShellFileServiceTests(unittest.TestCase):
    def test_open_existing_file_uses_system_opener(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "hello.txt"
            path.write_text("hello", encoding="utf-8")
            opener = Mock()
            service = ShellFileService(opener=opener)

            result = service.open_path(path)

        self.assertTrue(result.ok)
        opener.assert_called_once()

    def test_open_missing_path_returns_readable_failure(self):
        service = ShellFileService(opener=Mock())
        result = service.open_path(Path("Z:/missing/nope.txt"))

        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, "not_found")
        self.assertIn("不存在", result.error_message)

    def test_reveal_uses_explorer_select_argument_list(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "name, with space.txt"
            path.write_text("x", encoding="utf-8")
            launcher = Mock()
            service = ShellFileService(process_launcher=launcher)

            with patch("desktop_assistant.services.shell_file_service.os.name", "nt"):
                result = service.reveal_in_explorer(path)

        self.assertTrue(result.ok)
        launcher.assert_called_once_with(["explorer.exe", f"/select,{str(path)}"])

    def test_rename_rejects_invalid_and_reserved_names(self):
        service = ShellFileService(opener=Mock())

        self.assertFalse(service.validate_new_name("bad/name.txt")[0])
        self.assertFalse(service.validate_new_name("CON.txt")[0])
        self.assertFalse(service.validate_new_name("  ")[0])

    def test_rename_file_success_and_conflict(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "old.txt"
            source.write_text("x", encoding="utf-8")
            conflict = Path(temp_dir) / "taken.txt"
            conflict.write_text("y", encoding="utf-8")
            service = ShellFileService(opener=Mock())

            conflict_result = service.rename_path(source, "taken.txt")
            result = service.rename_path(source, "new.txt")

            self.assertFalse(conflict_result.ok)
            self.assertEqual(conflict_result.error_code, "target_exists")
            self.assertTrue(result.ok)
            self.assertTrue((Path(temp_dir) / "new.txt").exists())

    def test_move_out_file_conflict_keeps_both_with_numbered_name(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_dir = Path(temp_dir) / "source"
            target_dir = Path(temp_dir) / "target"
            source_dir.mkdir()
            target_dir.mkdir()
            source = source_dir / "note.txt"
            source.write_text("new", encoding="utf-8")
            (target_dir / "note.txt").write_text("old", encoding="utf-8")
            service = ShellFileService(opener=Mock())

            result = service.move_out(source, target_dir)

            self.assertTrue(result.ok)
            self.assertEqual(Path(result.destination_path).name, "note (1).txt")
            self.assertTrue((target_dir / "note.txt").exists())
            self.assertTrue((target_dir / "note (1).txt").exists())

    def test_move_out_folder_conflict_does_not_merge(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_dir = Path(temp_dir) / "source" / "folder"
            target_dir = Path(temp_dir) / "target"
            source_dir.mkdir(parents=True)
            target_dir.mkdir()
            (target_dir / "folder").mkdir()
            service = ShellFileService(opener=Mock())

            result = service.move_out(source_dir, target_dir)

            self.assertFalse(result.ok)
            self.assertEqual(result.error_code, "folder_target_exists")
            self.assertTrue(source_dir.exists())

    def test_recycle_uses_shell_operation_and_does_not_permanently_delete(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "trash.txt"
            source.write_text("x", encoding="utf-8")
            shell_operation = Mock(return_value=0)
            service = ShellFileService(opener=Mock(), shell_file_operation=shell_operation)

            with patch("desktop_assistant.services.shell_file_service.os.name", "nt"):
                result = service.move_to_recycle_bin(source)

            self.assertTrue(result.ok)
            shell_operation.assert_called_once_with(source)


if __name__ == "__main__":
    unittest.main()
