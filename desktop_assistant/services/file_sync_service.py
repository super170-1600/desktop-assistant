from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QTimer

from desktop_assistant.constants import ALL_BOXES_VIEW_INDEX
from desktop_assistant.dialogs import show_info
from desktop_assistant.storage import (
    SHORTCUT_STORAGE_DIR,
    desktop_dirs,
    save_config,
    scan_desktop_apps,
)


class FileSyncService:
    def __init__(self, assistant):
        self.assistant = assistant
        self.syncing = False
        self.pause_count = 0
        self.watcher = QFileSystemWatcher(assistant)
        self.watcher.directoryChanged.connect(self.schedule)
        self.timer = QTimer(assistant)
        self.timer.setSingleShot(True)
        self.timer.setInterval(700)
        self.timer.timeout.connect(lambda: self.sync(show_message=False, rebuild_windows=False))
        self.refresh_watches()
        QTimer.singleShot(0, lambda: self.sync(show_message=False, rebuild_windows=False))

    def refresh_watches(self):
        watched = set(self.watcher.directories())
        targets = {str(path) for path in desktop_dirs()}
        if SHORTCUT_STORAGE_DIR.exists():
            targets.add(str(SHORTCUT_STORAGE_DIR))

        stale = list(watched - targets)
        if stale:
            self.watcher.removePaths(stale)

        missing = [path for path in targets - watched if Path(path).exists()]
        if missing:
            self.watcher.addPaths(missing)

    def schedule(self, *_args):
        if self.pause_count > 0:
            return
        if self.syncing:
            return
        if self.timer.isActive():
            self.timer.setInterval(min(5000, self.timer.interval() + 800))
        else:
            self.timer.setInterval(900)
        self.timer.start()

    def sync(self, show_message=False, rebuild_windows=True):
        if self.pause_count > 0:
            return

        assistant = self.assistant
        self.syncing = True
        try:
            previous_index = assistant.current_box_index
            previous_name = ""
            boxes = assistant.config.get("boxes", [])
            if previous_index >= 0 and previous_index < len(boxes):
                previous_name = boxes[previous_index].get("name", "")

            visible_states = {}
            if rebuild_windows:
                visible_states = {
                    key: window.isVisible()
                    for key, window in assistant.container_windows.items()
                }

            assistant.config["boxes"] = scan_desktop_apps(assistant.config.get("boxes", []), assistant.config)
            save_config(assistant.config)
            self.refresh_watches()

            if previous_index >= 0:
                assistant.current_box_index = next(
                    (
                        index
                        for index, box in enumerate(assistant.config.get("boxes", []))
                        if box.get("name") == previous_name
                    ),
                    ALL_BOXES_VIEW_INDEX,
                )
            else:
                assistant.current_box_index = previous_index

            assistant.update_desktop_status()
            if rebuild_windows:
                assistant.rebuild_container_windows()
                for key, window in assistant.container_windows.items():
                    if visible_states.get(key) is False:
                        window.hide()
            else:
                assistant.refresh_container_windows()
            assistant.update_container_button_text()
            assistant.show_box(assistant.current_box_index)
        finally:
            self.syncing = False
            self.timer.setInterval(900)

        if show_message:
            show_info(assistant, "同步完成", "桌面项目、收纳目录和控制面板已经同步。")

    def pause(self):
        self.pause_count += 1
        self.timer.stop()

    def resume(self):
        self.pause_count = max(0, self.pause_count - 1)
        if self.pause_count == 0:
            self.refresh_watches()
