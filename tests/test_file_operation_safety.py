import tempfile
import unittest
import stat
from pathlib import Path
from unittest.mock import patch

from desktop_assistant.services.file_transaction_service import (
    FileOperationJournal,
    FileTransactionService,
    OperationCancelled,
)


class FileOperationSafetyTests(unittest.TestCase):
    def test_copy_preserves_read_only_file_without_cleanup_failure(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source" / "readonly.txt"
            target = root / "target" / "readonly.txt"
            source.parent.mkdir()
            source.write_text("readonly", encoding="utf-8")
            source.chmod(stat.S_IREAD)

            try:
                operation = FileTransactionService().transfer(source, target, move=False)

                self.assertEqual("completed", operation["status"])
                self.assertTrue(source.exists())
                self.assertEqual("readonly", target.read_text(encoding="utf-8"))
            finally:
                source.chmod(stat.S_IWRITE)
                if target.exists():
                    target.chmod(stat.S_IWRITE)

    def test_move_commits_verified_target_then_removes_source(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.txt"
            target = root / "warehouse" / "source.txt"
            source.write_text("do not lose", encoding="utf-8")
            service = FileTransactionService()

            operation = service.transfer(source, target, move=True)

            self.assertFalse(source.exists())
            self.assertEqual("do not lose", target.read_text(encoding="utf-8"))
            self.assertEqual("completed", operation["status"])
            self.assertEqual(1, operation["signature"]["files"])
            self.assertEqual(11, operation["signature"]["bytes"])
            self.assertEqual(64, len(operation["signature"]["sha256"]))

    def test_cancel_before_commit_removes_staging_and_keeps_source(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "project"
            target = root / "warehouse" / "project"
            source.mkdir()
            (source / "one.txt").write_text("one", encoding="utf-8")
            (source / "two.txt").write_text("two", encoding="utf-8")
            service = FileTransactionService()
            calls = 0

            def cancel_check():
                nonlocal calls
                calls += 1
                return calls >= 4

            with self.assertRaises(OperationCancelled):
                service.transfer(source, target, move=True, cancel_check=cancel_check)

            self.assertTrue((source / "one.txt").exists())
            self.assertTrue((source / "two.txt").exists())
            self.assertFalse(target.exists())
            self.assertEqual([], list(target.parent.glob(".desktop-assistant-tmp-*")))

    def test_cancel_after_commit_keeps_source_and_target_as_safe_copy(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.txt"
            target = root / "warehouse" / "source.txt"
            source.write_text("do not lose", encoding="utf-8")
            service = FileTransactionService()
            cancelled = False
            original_replace = __import__("os").replace

            def replace_and_cancel(staging, destination):
                nonlocal cancelled
                original_replace(staging, destination)
                cancelled = True

            with patch("desktop_assistant.services.file_transaction_service.os.replace", side_effect=replace_and_cancel):
                with self.assertRaises(OperationCancelled) as raised:
                    service.transfer(source, target, move=True, cancel_check=lambda: cancelled)

            self.assertTrue(source.exists())
            self.assertTrue(target.exists())
            self.assertEqual("copy", raised.exception.operation["kind"])
            self.assertEqual("committed", raised.exception.operation["status"])

    def test_move_undo_restores_original_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "Desktop" / "project"
            target = root / "warehouse" / "project"
            source.mkdir(parents=True)
            (source / "work.txt").write_text("content", encoding="utf-8")
            service = FileTransactionService()

            operation = service.transfer(source, target, move=True)
            service.undo(operation)

            self.assertTrue((source / "work.txt").exists())
            self.assertFalse(target.exists())

    def test_undo_refuses_to_overwrite_changed_target(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.txt"
            target = root / "warehouse" / "source.txt"
            source.write_text("original", encoding="utf-8")
            service = FileTransactionService()
            operation = service.transfer(source, target, move=True)
            target.write_text("user changed this", encoding="utf-8")

            with self.assertRaises(OSError):
                service.undo(operation)

            self.assertFalse(source.exists())
            self.assertEqual("user changed this", target.read_text(encoding="utf-8"))

    def test_undo_detects_same_size_content_change(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.txt"
            target = root / "warehouse" / "source.txt"
            source.write_text("original", encoding="utf-8")
            service = FileTransactionService()
            operation = service.transfer(source, target, move=True)
            target.write_text("changed!", encoding="utf-8")

            with self.assertRaises(OSError):
                service.undo(operation)

            self.assertFalse(source.exists())
            self.assertEqual("changed!", target.read_text(encoding="utf-8"))

    def test_journal_persists_operation_states(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.txt"
            target = root / "warehouse" / "source.txt"
            journal = FileOperationJournal(root / "operations.jsonl")
            service = FileTransactionService(journal)
            source.write_text("logged", encoding="utf-8")

            operation = service.transfer(source, target, move=True)
            records = journal.recent()

            self.assertGreaterEqual(len(records), 3)
            self.assertEqual(operation["id"], records[-1]["id"])
            self.assertEqual("completed", records[-1]["status"])

    def test_journal_reports_only_latest_incomplete_states(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            journal = FileOperationJournal(Path(temp_dir) / "operations.jsonl")
            journal.append({"id": "done", "status": "started"})
            journal.append({"id": "pending", "status": "started"})
            journal.append({"id": "done", "status": "completed"})

            self.assertEqual(["pending"], [item["id"] for item in journal.incomplete()])

    def test_startup_reconcile_keeps_both_copies_after_committed_move_interruption(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.txt"
            target = root / "warehouse" / "source.txt"
            source.write_text("safe", encoding="utf-8")
            target.parent.mkdir()
            target.write_text("safe", encoding="utf-8")
            journal = FileOperationJournal(root / "operations.jsonl")
            journal.append(
                {
                    "id": "pending",
                    "kind": "move",
                    "source": str(source),
                    "target": str(target),
                    "status": "committed",
                }
            )
            service = FileTransactionService(journal)

            reconciled = service.reconcile_incomplete()

            self.assertTrue(source.exists())
            self.assertTrue(target.exists())
            self.assertEqual("copy", reconciled[0]["kind"])
            self.assertEqual("completed", journal.latest_states()[0]["status"])
            self.assertEqual([], journal.incomplete())

    def test_startup_reconcile_cleans_only_staging_for_uncommitted_operation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.txt"
            target = root / "warehouse" / "source.txt"
            source.write_text("safe", encoding="utf-8")
            target.parent.mkdir()
            staging = target.parent / ".desktop-assistant-tmp-pending"
            staging.write_text("partial", encoding="utf-8")
            journal = FileOperationJournal(root / "operations.jsonl")
            journal.append(
                {
                    "id": "pending",
                    "kind": "move",
                    "source": str(source),
                    "target": str(target),
                    "status": "started",
                }
            )
            service = FileTransactionService(journal)

            service.reconcile_incomplete()

            self.assertTrue(source.exists())
            self.assertFalse(target.exists())
            self.assertFalse(staging.exists())
            self.assertEqual("cancelled", journal.latest_states()[0]["status"])


if __name__ == "__main__":
    unittest.main()
