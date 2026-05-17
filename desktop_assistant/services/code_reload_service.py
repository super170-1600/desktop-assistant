import sys
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QProcess, QTimer
from PySide6.QtWidgets import QApplication

from desktop_assistant.dialogs import ask_confirmation, show_warning
from desktop_assistant.storage import APP_ROOT


class CodeReloadService:
    def __init__(self, assistant):
        self.assistant = assistant
        self.restart_prompted = False
        self.watcher = QFileSystemWatcher(assistant)
        self.watcher.fileChanged.connect(self.schedule_restart_prompt)
        self.watcher.directoryChanged.connect(self.schedule_restart_prompt)
        self.timer = QTimer(assistant)
        self.timer.setSingleShot(True)
        self.timer.setInterval(900)
        self.timer.timeout.connect(self.prompt_restart)
        self.refresh_watches()
        self.snapshot = self.file_snapshot()

    def paths(self):
        entry_file = APP_ROOT / "desktop-assistant.py"
        package_dir = APP_ROOT / "desktop_assistant"
        files = [entry_file]
        if package_dir.exists():
            files.extend(sorted(package_dir.rglob("*.py")))

        directories = [APP_ROOT]
        if package_dir.exists():
            directories.append(package_dir)
            for child_name in ("containers", "dialogs", "services"):
                child = package_dir / child_name
                if child.exists():
                    directories.append(child)

        return files, directories

    def file_snapshot(self):
        files, _directories = self.paths()
        snapshot = {}
        for path in files:
            try:
                snapshot[str(path)] = path.stat().st_mtime_ns
            except OSError:
                continue
        return snapshot

    def refresh_watches(self, *_args):
        files, directories = self.paths()
        watched_files = set(self.watcher.files())
        watched_dirs = set(self.watcher.directories())
        file_targets = {str(path) for path in files if path.exists()}
        dir_targets = {str(path) for path in directories if path.exists()}

        stale_files = list(watched_files - file_targets)
        if stale_files:
            self.watcher.removePaths(stale_files)
        stale_dirs = list(watched_dirs - dir_targets)
        if stale_dirs:
            self.watcher.removePaths(stale_dirs)

        missing_files = [path for path in file_targets - watched_files if Path(path).exists()]
        if missing_files:
            self.watcher.addPaths(missing_files)
        missing_dirs = [path for path in dir_targets - watched_dirs if Path(path).exists()]
        if missing_dirs:
            self.watcher.addPaths(missing_dirs)

    def schedule_restart_prompt(self, *_args):
        snapshot = self.file_snapshot()
        if snapshot == self.snapshot:
            self.refresh_watches()
            return

        self.snapshot = snapshot
        self.refresh_watches()
        self.timer.start()

    def prompt_restart(self):
        if self.restart_prompted:
            return

        self.restart_prompted = True
        should_restart = ask_confirmation(
            self.assistant,
            "检测到代码更新",
            "代码文件已经变化。要重启桌面助手并加载新版本吗？",
        )
        if should_restart:
            self.restart()
        else:
            self.restart_prompted = False

    def restart(self):
        assistant = self.assistant
        assistant.save_layout(show_message=False)
        assistant.save_window_position()
        script_path = str((APP_ROOT / "desktop-assistant.py").resolve())
        work_dir = str(APP_ROOT)
        if QProcess.startDetached(sys.executable, [script_path], work_dir):
            QApplication.quit()
        else:
            show_warning(assistant, "重启失败", "无法启动新的桌面助手进程。")
            self.restart_prompted = False
