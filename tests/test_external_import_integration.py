import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop_assistant.services import file_operation_service


class ExternalImportIntegrationTests(unittest.TestCase):
    def test_failed_folder_move_is_reported_without_creating_reference(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop = root / "Desktop"
            source = desktop / "project"
            source.mkdir(parents=True)
            (source / "work.txt").write_text("keep", encoding="utf-8")
            completed = []
            thread = file_operation_service.ExternalPathImportThread(0, [source])
            thread.completed.connect(lambda *result: completed.append(result))
            with (
                patch.object(file_operation_service, "SHORTCUT_STORAGE_DIR", root / "warehouse"),
                patch.object(file_operation_service, "FILE_OPERATION_LOG_PATH", root / "operations.jsonl"),
                patch.object(file_operation_service, "desktop_dirs", return_value=[desktop]),
                patch.object(file_operation_service.FileTransactionService, "transfer", side_effect=PermissionError("file in use")),
            ):
                thread.run()
            self.assertEqual([], completed[0][1])
            self.assertIn("file in use", completed[0][2][0])
            self.assertEqual("keep", (source / "work.txt").read_text(encoding="utf-8"))

    def test_desktop_file_import_returns_transaction_for_real_undo(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop = root / "Desktop"
            warehouse = root / "warehouse"
            desktop.mkdir()
            source = desktop / "important.txt"
            source.write_text("important", encoding="utf-8")
            completed = []
            thread = file_operation_service.ExternalPathImportThread(2, [source])
            thread.completed.connect(
                lambda box, entries, failed, cancelled: completed.append((box, entries, failed, cancelled))
            )

            with (
                patch.object(file_operation_service, "SHORTCUT_STORAGE_DIR", warehouse),
                patch.object(file_operation_service, "FILE_OPERATION_LOG_PATH", root / "operations.jsonl"),
                patch.object(file_operation_service, "desktop_dirs", return_value=[desktop]),
            ):
                thread.run()

            self.assertEqual(2, completed[0][0])
            self.assertEqual([], completed[0][2])
            self.assertFalse(completed[0][3])
            target, previous_path, operation = completed[0][1][0]
            self.assertEqual(str(warehouse / "important.txt"), target)
            self.assertEqual(str(source), previous_path)
            self.assertEqual("move", operation["kind"])
            self.assertEqual("completed", operation["status"])
            self.assertFalse(source.exists())
            self.assertTrue(Path(target).exists())

    def test_protected_or_large_folder_is_added_as_reference_without_moving(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "programming"
            source.mkdir()
            (source / "project.txt").write_text("keep", encoding="utf-8")
            completed = []
            thread = file_operation_service.ExternalPathImportThread(1, [source])
            thread.completed.connect(
                lambda box, entries, failed, cancelled: completed.append((box, entries, failed, cancelled))
            )

            with patch.object(
                file_operation_service,
                "reference_reason",
                return_value="包含桌面助手自身文件",
            ):
                thread.run()

            self.assertEqual([], completed[0][2])
            self.assertEqual("reference", completed[0][1][0]["kind"])
            self.assertEqual(str(source), completed[0][1][0]["path"])
            self.assertTrue((source / "project.txt").exists())


if __name__ == "__main__":
    unittest.main()
