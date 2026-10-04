import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from desktop_assistant.storage import (
    FILE_OPERATION_LOG_PATH,
    SHORTCUT_STORAGE_DIR,
    desktop_dirs,
    is_inside_folder,
    storage_dirs,
    unique_path,
)
from desktop_assistant.services.import_policy import reference_reason
from desktop_assistant.services.file_transaction_service import (
    FileOperationJournal,
    FileTransactionService,
    OperationCancelled,
)


class ExternalPathImportThread(QThread):
    completed = Signal(int, object, object, bool)
    progress = Signal(int, int, str)

    def __init__(self, target_box_index, paths, parent=None):
        super().__init__(parent)
        self.target_box_index = target_box_index
        self.paths = [Path(path) for path in paths]
        self.cancel_event = threading.Event()
        self.reference_reasons = {}

    def cancel(self):
        self.cancel_event.set()

    def run(self):
        SHORTCUT_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        entries = []
        failed = []
        completed_units = 0
        cancelled = False
        transaction_service = FileTransactionService(FileOperationJournal(FILE_OPERATION_LOG_PATH))

        self.progress.emit(0, 0, "正在扫描要收纳的项目...")
        total_units = self.count_total_units()

        for source in self.paths:
            if self.cancel_event.is_set():
                cancelled = True
                break

            if not source.exists():
                failed.append(f"{source.name}: 文件不存在")
                completed_units += 1
                self.progress.emit(completed_units, total_units, f"跳过不存在的项目：{source.name}")
                continue

            target = None
            source_in_storage = False
            previous_path = ""
            operation = None
            try:
                source_in_storage = any(is_inside_folder(source, folder) for folder in storage_dirs())
                source_on_desktop = any(is_inside_folder(source, folder) for folder in desktop_dirs())

                reason = self.should_keep_as_reference(source)
                if reason:
                    target = source
                    previous_path = ""
                    completed_units += 1
                    self.progress.emit(completed_units, total_units, f"已作为引用加入：{source.name}")
                    entries.append(
                        {
                            "name": source.name,
                            "path": str(source),
                            "kind": "reference",
                            "reference_reason": reason,
                        }
                    )
                    continue

                if source_in_storage:
                    target = source
                    previous_path = ""
                    completed_units += 1
                    self.progress.emit(completed_units, total_units, f"已加入：{source.name}")
                else:
                    target = unique_path(SHORTCUT_STORAGE_DIR, source.name)
                    if source_on_desktop:
                        previous_path = str(source)
                        operation = transaction_service.transfer(
                            source,
                            target,
                            move=True,
                            cancel_check=self.cancel_event.is_set,
                            progress=lambda path: self.progress.emit(
                                completed_units,
                                total_units,
                                f"正在移动：{path.name}",
                            ),
                        )
                        completed_units += max(1, operation.get("signature", {}).get("files", 1))
                    else:
                        operation = transaction_service.transfer(
                            source,
                            target,
                            move=False,
                            cancel_check=self.cancel_event.is_set,
                            progress=lambda path: self.progress.emit(
                                completed_units,
                                total_units,
                                f"正在复制：{path.name}",
                            ),
                        )
                        completed_units += max(1, operation.get("signature", {}).get("files", 1))
                        previous_path = ""

                if self.cancel_event.is_set():
                    cancelled = True
                    if target and target.exists():
                        entries.append((str(target), previous_path, operation))
                    break

                entries.append((str(target), previous_path, operation if not source_in_storage else None))
                self.progress.emit(completed_units, total_units, f"已完成：{source.name}")
            except OperationCancelled as error:
                cancelled = True
                operation = error.operation or {}
                if target and target.exists():
                    entries.append((str(target), previous_path, operation))
                break
            except Exception as error:
                failed.append(f"{source.name}: {error}")
                completed_units += 1
                self.progress.emit(completed_units, total_units, f"处理失败：{source.name}")

        self.completed.emit(self.target_box_index, entries, failed, cancelled)

    def count_total_units(self):
        total = 0
        for source in self.paths:
            if self.cancel_event.is_set():
                break
            if self.should_keep_as_reference(source):
                total += 1
            elif source.is_dir():
                total += max(1, self.count_directory_files(source))
            else:
                total += 1
        return max(1, total)

    def count_directory_files(self, folder):
        count = 0
        try:
            for _root, _dirs, files in os_walk(folder):
                if self.cancel_event.is_set():
                    break
                count += len(files)
        except OSError:
            return 1
        return count

    def should_keep_as_reference(self, source):
        key = str(Path(source))
        if key not in self.reference_reasons:
            self.reference_reasons[key] = reference_reason(source)
        return self.reference_reasons[key]


def os_walk(folder):
    import os

    return os.walk(str(folder))
