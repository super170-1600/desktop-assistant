import shutil
import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from desktop_assistant.storage import (
    APP_ROOT,
    SHORTCUT_STORAGE_DIR,
    desktop_dirs,
    is_inside_folder,
    unique_path,
)


class ExternalPathImportThread(QThread):
    completed = Signal(int, object, object, bool)
    progress = Signal(int, int, str)

    def __init__(self, target_box_index, paths, parent=None):
        super().__init__(parent)
        self.target_box_index = target_box_index
        self.paths = [Path(path) for path in paths]
        self.cancel_event = threading.Event()

    def cancel(self):
        self.cancel_event.set()

    def run(self):
        SHORTCUT_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        entries = []
        failed = []
        completed_units = 0
        cancelled = False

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
            try:
                source_in_storage = is_inside_folder(source, SHORTCUT_STORAGE_DIR)
                source_on_desktop = any(is_inside_folder(source, folder) for folder in desktop_dirs())

                if source.is_dir() and self.should_keep_as_reference(source):
                    target = source
                    previous_path = ""
                    completed_units += 1
                    self.progress.emit(completed_units, total_units, f"已作为引用加入：{source.name}")
                    entries.append({"name": source.name, "path": str(source), "kind": "reference"})
                    continue

                if source_in_storage:
                    target = source
                    previous_path = ""
                    completed_units += 1
                    self.progress.emit(completed_units, total_units, f"已加入：{source.name}")
                else:
                    target = unique_path(SHORTCUT_STORAGE_DIR, source.name)
                    if source_on_desktop:
                        if source.is_dir():
                            completed_units = self.move_directory(source, target, completed_units, total_units)
                        else:
                            self.progress.emit(completed_units, total_units, f"正在移动：{source.name}")
                            shutil.move(str(source), str(target))
                            completed_units += 1
                        previous_path = str(source)
                    elif source.is_dir():
                        completed_units = self.copy_directory(source, target, completed_units, total_units)
                        previous_path = ""
                    else:
                        self.progress.emit(completed_units, total_units, f"正在复制：{source.name}")
                        shutil.copy2(str(source), str(target))
                        completed_units += 1
                        previous_path = ""

                if self.cancel_event.is_set():
                    cancelled = True
                    if target and not source_in_storage:
                        self.remove_partial_target(target)
                    break

                entries.append((str(target), previous_path))
                self.progress.emit(completed_units, total_units, f"已完成：{source.name}")
            except Exception as error:
                if target and not source_in_storage:
                    self.remove_partial_target(target)
                if source.is_dir() and source.exists() and not self.cancel_event.is_set():
                    entries.append({"name": source.name, "path": str(source), "kind": "reference"})
                    completed_units += 1
                    self.progress.emit(completed_units, total_units, f"复制失败，已改为引用：{source.name}")
                    continue
                failed.append(f"{source.name}: {error}")
                completed_units += 1
                self.progress.emit(completed_units, total_units, f"处理失败：{source.name}")

        self.completed.emit(self.target_box_index, entries, failed, cancelled)

    def count_total_units(self):
        total = 0
        for source in self.paths:
            if self.cancel_event.is_set():
                break
            if source.is_dir() and self.should_keep_as_reference(source):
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

    def copy_directory(self, source, target, completed_units, total_units):
        target.mkdir(parents=True, exist_ok=True)
        copied_file = False

        for root, dirs, files in os_walk(source):
            if self.cancel_event.is_set():
                return completed_units

            root_path = Path(root)
            target_root = target / root_path.relative_to(source)
            target_root.mkdir(parents=True, exist_ok=True)
            for directory in dirs:
                (target_root / directory).mkdir(parents=True, exist_ok=True)

            for filename in files:
                if self.cancel_event.is_set():
                    return completed_units

                source_file = root_path / filename
                target_file = target_root / filename
                self.progress.emit(completed_units, total_units, f"正在复制：{source_file.name}")
                shutil.copy2(str(source_file), str(target_file))
                copied_file = True
                completed_units += 1
                self.progress.emit(completed_units, total_units, f"已复制：{source_file.name}")

        if not copied_file:
            completed_units += 1
            self.progress.emit(completed_units, total_units, f"已创建空文件夹：{source.name}")

        return completed_units

    def move_directory(self, source, target, completed_units, total_units):
        completed_units = self.copy_directory(source, target, completed_units, total_units)
        if self.cancel_event.is_set():
            return completed_units

        self.progress.emit(completed_units, total_units, f"正在整理原位置：{source.name}")
        shutil.rmtree(str(source))
        return completed_units

    def remove_partial_target(self, target):
        try:
            if target.is_dir():
                shutil.rmtree(str(target))
            elif target.exists():
                target.unlink()
        except OSError:
            pass

    def should_keep_as_reference(self, source):
        return is_inside_folder(APP_ROOT, source) or is_inside_folder(source, APP_ROOT)


def os_walk(folder):
    import os

    return os.walk(str(folder))
