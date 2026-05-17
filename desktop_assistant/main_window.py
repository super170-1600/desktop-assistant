import os
import shutil
import sys
from copy import deepcopy
from datetime import date
from pathlib import Path

from PySide6.QtCore import QEvent, QFileInfo, QPoint, QRect, Qt
from PySide6.QtGui import QAction, QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QFileIconProvider,
    QVBoxLayout,
    QWidget,
)

from desktop_assistant import box_model
from desktop_assistant.constants import ALL_BOXES_VIEW_INDEX, TASK_VIEW_INDEX
from desktop_assistant.containers import CategoryContainer
from desktop_assistant.dialogs import (
    ImportProgressDialog,
    MergeConfirmDialog,
    ShortcutSelectionDialog,
    ask_confirmation,
    ask_text,
    show_info,
    show_warning,
)
from desktop_assistant.desktop_pet import DesktopPet
from desktop_assistant.file_actions import move_to_recycle_bin
from desktop_assistant.geometry import snapped_position, snapped_resize_geometry
from desktop_assistant.storage import (
    APP_ROOT,
    AUTOSTART_RUN_VALUE_NAME,
    AUTOSTART_SHORTCUT_PATH,
    CONFIG_PATH,
    LEGACY_AUTOSTART_SHORTCUT_PATH,
    SHORTCUT_STORAGE_DIR,
    desktop_dirs,
    icon_file_from_url,
    is_inside_folder,
    load_config,
    save_config,
    shortcut_files,
    unique_path,
)
from desktop_assistant.services import CodeReloadService, ExternalPathImportThread, FileSyncService
from desktop_assistant.styles import POPUP_MENU_STYLE
from desktop_assistant.system_items import (
    SYSTEM_ITEMS,
    set_system_desktop_icon_hidden,
    system_desktop_icon_hidden,
    system_item_by_path,
)
from desktop_assistant.widgets import AppButton, DragScrollBar


class DesktopAssistant(QWidget):
    RESIZE_MARGIN = 8
    MIN_WIDTH = 460
    MIN_HEIGHT = 280

    def __init__(self):
        super().__init__()

        self.config = load_config()
        self.undo_stack = []
        self.current_box_index = TASK_VIEW_INDEX
        self.dragging = False
        self.drag_position = QPoint()
        self.resizing = False
        self.resize_edges = set()
        self.resize_start_geometry = None
        self.resize_start_position = QPoint()
        self.icon_provider = QFileIconProvider()
        self.container_windows = {}
        self.control_collapsed = bool(self.config.get("control_panel", {}).get("collapsed", False))
        self.file_sync_service = None
        self.code_reload_service = None
        self.pet_window = None
        self.file_operation_threads = []
        self.file_operation_dialogs = {}
        self.refresh_autostart_if_enabled()

        self.setWindowTitle("桌面软件收纳盒")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.setMinimumSize(self.MIN_WIDTH, self.MIN_HEIGHT)

        self.init_ui()
        self.restore_window_position()
        self.show_box(TASK_VIEW_INDEX)
        self.show_container_windows()
        self.show_box(self.current_box_index)

        screen = QGuiApplication.primaryScreen()
        if screen:
            screen.geometryChanged.connect(self.handle_screen_changed)
            screen.availableGeometryChanged.connect(self.handle_screen_changed)

        self.file_sync_service = FileSyncService(self)
        self.code_reload_service = CodeReloadService(self)
        self.pet_window = DesktopPet(self)
        if self.config.setdefault("pet", {}).get("visible", True):
            self.pet_window.show()

    def init_ui(self):
        root = QVBoxLayout()
        root.setContentsMargins(0, 0, 0, 0)

        self.panel = QWidget()
        self.panel.setObjectName("panel")

        panel_layout = QVBoxLayout()
        panel_layout.setContentsMargins(14, 12, 14, 14)
        panel_layout.setSpacing(12)

        self.title_bar = QWidget()
        title_layout = QHBoxLayout()
        title_layout.setContentsMargins(0, 0, 0, 0)

        self.title_label = QLabel("桌面软件收纳盒")
        self.title_label.setObjectName("titleLabel")

        self.fold_control_button = QPushButton("⌃")
        self.fold_control_button.setObjectName("actionButton")
        self.fold_control_button.setFixedSize(32, 28)
        self.fold_control_button.clicked.connect(self.toggle_control_panel)

        self.fullscreen_button = QPushButton("□")
        self.fullscreen_button.setObjectName("actionButton")
        self.fullscreen_button.setFixedSize(32, 28)
        self.fullscreen_button.setToolTip("全屏控制面板")
        self.fullscreen_button.clicked.connect(self.toggle_fullscreen)

        self.close_button = QPushButton("×")
        self.close_button.setObjectName("closeButton")
        self.close_button.setFixedSize(28, 28)
        self.close_button.clicked.connect(self.close)

        title_layout.addWidget(self.title_label)
        title_layout.addStretch()
        title_layout.addWidget(self.fold_control_button)
        title_layout.addWidget(self.fullscreen_button)
        title_layout.addWidget(self.close_button)
        self.title_bar.setLayout(title_layout)

        self.control_body = QWidget()
        control_body_layout = QVBoxLayout()
        control_body_layout.setContentsMargins(0, 0, 0, 0)
        control_body_layout.setSpacing(12)

        self.action_panel = QFrame()
        self.action_panel.setObjectName("actionPanel")
        action_layout = QGridLayout()
        action_layout.setContentsMargins(10, 8, 10, 8)
        action_layout.setSpacing(8)

        self.desktop_status_label = QLabel()
        self.desktop_status_label.setObjectName("statusLabel")

        self.collect_button = QPushButton("收纳桌面")
        self.collect_button.setObjectName("actionButton")
        self.collect_button.setMinimumSize(76, 30)
        self.collect_button.clicked.connect(self.collect_desktop_shortcuts)

        self.restore_shortcuts_button = QPushButton("恢复桌面")
        self.restore_shortcuts_button.setObjectName("actionButton")
        self.restore_shortcuts_button.setMinimumSize(76, 30)
        self.restore_shortcuts_button.clicked.connect(self.restore_desktop_shortcuts)

        self.container_button = QPushButton("隐藏容器")
        self.container_button.setObjectName("actionButton")
        self.container_button.setMinimumSize(76, 30)
        self.container_button.clicked.connect(self.toggle_container_windows)

        self.save_layout_button = QPushButton("保存布局")
        self.save_layout_button.setObjectName("actionButton")
        self.save_layout_button.setMinimumSize(76, 30)
        self.save_layout_button.clicked.connect(lambda checked=False: self.save_layout(show_message=True))

        self.apply_layout_button = QPushButton("应用布局")
        self.apply_layout_button.setObjectName("actionButton")
        self.apply_layout_button.setMinimumSize(76, 30)
        self.apply_layout_button.clicked.connect(self.apply_saved_layout)

        self.add_container_button = QPushButton("添加容器")
        self.add_container_button.setObjectName("actionButton")
        self.add_container_button.setMinimumSize(76, 30)
        self.add_container_button.clicked.connect(self.add_container)

        self.system_item_button = QPushButton("系统图标")
        self.system_item_button.setObjectName("actionButton")
        self.system_item_button.setMinimumSize(76, 30)
        self.system_item_button.clicked.connect(self.show_system_item_menu)

        self.clean_desktop_button = QPushButton("清理桌面")
        self.clean_desktop_button.setObjectName("actionButton")
        self.clean_desktop_button.setMinimumSize(76, 30)
        self.clean_desktop_button.clicked.connect(self.clean_collected_desktop_items)

        self.pet_button = QPushButton("桌宠")
        self.pet_button.setObjectName("actionButton")
        self.pet_button.setMinimumSize(56, 30)
        self.pet_button.clicked.connect(self.toggle_desktop_pet)

        self.autostart_button = QPushButton()
        self.autostart_button.setObjectName("actionButton")
        self.autostart_button.setMinimumSize(76, 30)
        self.autostart_button.clicked.connect(self.toggle_autostart)

        self.undo_button = QPushButton("撤销")
        self.undo_button.setObjectName("actionButton")
        self.undo_button.setMinimumSize(56, 30)
        self.undo_button.clicked.connect(self.undo_last_change)

        self.scan_button = QPushButton("同步")
        self.scan_button.setObjectName("actionButton")
        self.scan_button.setMinimumSize(56, 30)
        self.scan_button.clicked.connect(lambda checked=False: self.sync_desktop(show_message=True))

        action_layout.addWidget(self.desktop_status_label, 0, 0, 1, 4)
        action_layout.addWidget(self.collect_button, 1, 0)
        action_layout.addWidget(self.restore_shortcuts_button, 1, 1)
        action_layout.addWidget(self.container_button, 1, 2)
        action_layout.addWidget(self.save_layout_button, 1, 3)
        action_layout.addWidget(self.add_container_button, 2, 0)
        action_layout.addWidget(self.system_item_button, 2, 1)
        action_layout.addWidget(self.clean_desktop_button, 2, 2)
        action_layout.addWidget(self.pet_button, 2, 3)
        action_layout.addWidget(self.autostart_button, 3, 0)
        action_layout.addWidget(self.apply_layout_button, 3, 1)
        action_layout.addWidget(self.undo_button, 3, 2)
        action_layout.addWidget(self.scan_button, 3, 3)
        self.action_panel.setLayout(action_layout)

        content = QHBoxLayout()
        content.setSpacing(12)

        self.box_list = QVBoxLayout()
        self.box_list.setSpacing(8)
        self.box_list.addStretch()

        self.box_panel = QFrame()
        self.box_panel.setObjectName("boxPanel")
        self.box_panel.setMinimumWidth(132)
        self.box_panel.setMaximumWidth(178)
        self.box_panel.setLayout(self.box_list)

        self.app_area = QScrollArea()
        self.app_area.setWidgetResizable(True)
        self.app_area.setObjectName("appArea")
        self.app_area.setVerticalScrollBar(DragScrollBar(Qt.Vertical, self.app_area))
        self.app_area.setHorizontalScrollBar(DragScrollBar(Qt.Horizontal, self.app_area))

        self.app_container = QWidget()
        self.app_grid = QGridLayout()
        self.app_grid.setContentsMargins(4, 4, 4, 4)
        self.app_grid.setHorizontalSpacing(10)
        self.app_grid.setVerticalSpacing(10)
        self.app_container.setLayout(self.app_grid)
        self.app_area.setWidget(self.app_container)

        content.addWidget(self.box_panel)
        content.addWidget(self.app_area, 1)

        control_body_layout.addWidget(self.action_panel)
        control_body_layout.addLayout(content, 1)
        self.control_body.setLayout(control_body_layout)

        panel_layout.addWidget(self.title_bar)
        panel_layout.addWidget(self.control_body, 1)

        self.panel.setLayout(panel_layout)
        root.addWidget(self.panel)
        self.setLayout(root)
        for widget in (
            self,
            self.panel,
            self.title_bar,
            self.title_label,
            self.control_body,
            self.action_panel,
            self.box_panel,
            self.app_area,
            self.app_area.viewport(),
            self.app_container,
        ):
            widget.setMouseTracking(True)
            widget.installEventFilter(self)

        self.setStyleSheet(
            """
            QWidget#panel {
                background-color: rgba(24, 26, 29, 150);
                border: 1px solid rgba(255, 255, 255, 46);
                border-radius: 14px;
            }

            QLabel#titleLabel {
                color: white;
                font-size: 16px;
                font-weight: 700;
            }

            QLabel#statusLabel {
                color: rgba(255, 255, 255, 205);
                font-size: 12px;
            }

            QLabel#sectionTitle {
                color: #ffffff;
                background-color: rgba(69, 137, 255, 120);
                border: 1px solid rgba(147, 197, 253, 190);
                border-radius: 8px;
                padding: 8px 10px;
                font-size: 15px;
                font-weight: 700;
            }

            QLabel#cardTitle {
                color: #111827;
                font-size: 14px;
                font-weight: 700;
            }

            QLabel#cardMeta,
            QLabel#taskMeta {
                color: #4b5563;
                font-size: 12px;
            }

            QFrame#actionPanel {
                background-color: rgba(255, 255, 255, 24);
                border: 1px solid rgba(255, 255, 255, 36);
                border-radius: 9px;
            }

            QFrame#boxSection {
                background-color: rgba(255, 255, 255, 252);
                border: 1px solid rgba(69, 137, 255, 170);
                border-radius: 10px;
            }

            QFrame#taskPanel {
                background-color: rgba(255, 247, 251, 245);
                border: 1px solid rgba(244, 114, 182, 130);
                border-radius: 10px;
            }

            QFrame#taskRow {
                background-color: rgba(255, 255, 255, 220);
                border: 1px solid rgba(244, 114, 182, 60);
                border-radius: 8px;
            }

            QLineEdit#taskInput {
                background-color: white;
                color: #111827;
                border: 1px solid #f0abc2;
                border-radius: 9px;
                padding: 7px 10px;
                font-size: 13px;
            }

            QCheckBox {
                color: #111827;
                font-size: 13px;
            }

            QFrame#boxPanel {
                background-color: rgba(255, 255, 255, 24);
                border: 1px solid rgba(255, 255, 255, 42);
                border-radius: 10px;
            }

            QScrollArea#appArea {
                background: transparent;
                border: 0;
            }

            QScrollArea#appArea QScrollBar:vertical {
                background-color: rgba(255, 255, 255, 18);
                border: 0;
                width: 12px;
                margin: 0;
            }

            QScrollArea#appArea QScrollBar::handle:vertical {
                background-color: rgba(255, 255, 255, 92);
                border-radius: 5px;
                min-height: 34px;
                margin: 1px 2px;
            }

            QScrollArea#appArea QScrollBar::handle:vertical:hover {
                background-color: rgba(255, 255, 255, 142);
            }

            QScrollArea#appArea QScrollBar::add-line:vertical,
            QScrollArea#appArea QScrollBar::sub-line:vertical {
                height: 0;
                width: 0;
            }

            QScrollArea#appArea QScrollBar::add-page:vertical,
            QScrollArea#appArea QScrollBar::sub-page:vertical {
                background: transparent;
            }

            QPushButton {
                background-color: rgba(255, 255, 255, 30);
                color: white;
                border: 1px solid rgba(255, 255, 255, 42);
                border-radius: 8px;
                font-size: 13px;
                padding: 7px;
                text-align: center;
            }

            QPushButton:hover {
                background-color: rgba(255, 255, 255, 58);
            }

            QPushButton:pressed {
                background-color: rgba(255, 255, 255, 82);
            }

            QPushButton#boxButton {
                text-align: left;
                font-size: 14px;
                padding-left: 12px;
            }

            QPushButton#activeBoxButton {
                background-color: rgba(69, 137, 255, 130);
                border-color: rgba(116, 170, 255, 210);
                text-align: left;
                font-size: 14px;
                padding-left: 12px;
            }

            QPushButton#appButton {
                min-width: 118px;
                min-height: 58px;
                max-width: 118px;
                max-height: 58px;
            }

            QToolButton#appButton {
                background-color: rgba(246, 248, 250, 238);
                color: #111827;
                border: 1px solid rgba(17, 24, 39, 90);
                border-radius: 8px;
                font-size: 12px;
                padding: 6px;
                min-width: 118px;
                min-height: 78px;
                max-width: 118px;
                max-height: 78px;
            }

            QToolButton#appButton:hover {
                background-color: rgba(255, 255, 255, 255);
                border-color: rgba(69, 137, 255, 190);
            }

            QToolButton#appButton:pressed {
                background-color: rgba(226, 232, 240, 255);
            }

            QToolButton#appRowButton {
                background-color: rgba(246, 248, 250, 238);
                color: #111827;
                border: 1px solid rgba(17, 24, 39, 70);
                border-radius: 8px;
                font-size: 12px;
                padding: 6px 10px;
                text-align: left;
                min-height: 42px;
            }

            QToolButton#appRowButton:hover {
                background-color: rgba(255, 255, 255, 255);
                border-color: rgba(69, 137, 255, 190);
            }

            QPushButton#smallButton {
                border-radius: 7px;
                font-size: 12px;
                padding: 0;
            }

            QPushButton#actionButton {
                border-radius: 7px;
                font-size: 12px;
                padding: 0;
            }

            QPushButton#cardButton {
                background-color: rgba(249, 168, 212, 90);
                color: #111827;
                border: 1px solid rgba(236, 72, 153, 120);
                border-radius: 8px;
                font-size: 12px;
                padding: 4px 8px;
            }

            QPushButton#cardButton:hover {
                background-color: rgba(249, 168, 212, 150);
            }

            QPushButton#cardButton:disabled {
                background-color: rgba(229, 231, 235, 150);
                color: #9ca3af;
                border-color: rgba(156, 163, 175, 100);
            }

            QPushButton#closeButton {
                background-color: rgba(238, 82, 83, 130);
                border-radius: 14px;
                font-size: 17px;
                font-weight: 700;
                padding: 0;
            }

            QPushButton#closeButton:hover {
                background-color: rgba(238, 82, 83, 210);
            }
            """
        )

        self.update_desktop_status()
        self.rebuild_box_buttons()
        self.update_autostart_button_text()
        self.apply_control_collapsed(self.control_collapsed, save=False)

    def update_desktop_status(self):
        desktop_count = sum(len(shortcut_files(folder, include_all=True)) for folder in desktop_dirs())
        stored_count = len(shortcut_files(SHORTCUT_STORAGE_DIR, include_all=True))
        unboxed_count = len(self.unboxed_hidden_shortcuts())
        suffix = f" · 未归类 {unboxed_count} 个" if unboxed_count else ""
        self.desktop_status_label.setText(f"桌面 {desktop_count} 个 · 已收纳 {stored_count} 个{suffix}")

    def unboxed_hidden_shortcuts(self):
        boxed_paths = {
            app.get("path", "").casefold()
            for box in self.config.get("boxes", [])
            for app in box.get("apps", [])
            if app.get("path")
        }
        return [
            path
            for path in shortcut_files(SHORTCUT_STORAGE_DIR, include_all=True)
            if str(path).casefold() not in boxed_paths
        ]

    def apply_control_collapsed(self, collapsed, save=True):
        self.control_collapsed = collapsed
        self.control_body.setVisible(not collapsed)
        self.fold_control_button.setText("⌄" if collapsed else "⌃")
        if collapsed:
            self.setMinimumSize(self.MIN_WIDTH, self.title_bar.sizeHint().height() + 28)
            self.resize(self.width(), self.title_bar.sizeHint().height() + 28)
        else:
            self.setMinimumSize(self.MIN_WIDTH, self.MIN_HEIGHT)
            self.restore_window_position()

        if save:
            self.config.setdefault("control_panel", {})["collapsed"] = collapsed
            save_config(self.config)

    def toggle_control_panel(self):
        self.apply_control_collapsed(not self.control_collapsed)

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.fullscreen_button.setText("□")
            self.fullscreen_button.setToolTip("全屏控制面板")
            self.restore_window_position()
        else:
            self.save_window_position()
            self.showFullScreen()
            self.fullscreen_button.setText("⧉")
            self.fullscreen_button.setToolTip("恢复控制面板")
        self.show_box(self.current_box_index)

    def toggle_desktop_pet(self):
        if not self.pet_window:
            self.pet_window = DesktopPet(self)

        visible = not self.pet_window.isVisible()
        self.config.setdefault("pet", {})["visible"] = visible
        save_config(self.config)
        if visible:
            self.pet_window.show()
            self.pet_window.raise_()
            self.pet_window.show_task_hint()
        else:
            self.pet_window.hide()

    def remember_state(self, label):
        self.undo_stack.append(
            {
                "label": label,
                "config": deepcopy(self.config),
                "current_box_index": self.current_box_index,
            }
        )
        self.undo_stack = self.undo_stack[-20:]

    def undo_last_change(self):
        if not self.undo_stack:
            show_info(self, "撤销", "没有可以撤销的操作。")
            return

        snapshot = self.undo_stack.pop()
        self.config = deepcopy(snapshot["config"])
        self.current_box_index = snapshot.get("current_box_index", self.current_box_index)
        save_config(self.config)
        if self.current_box_index >= 0:
            self.current_box_index = min(self.current_box_index, len(self.config.get("boxes", [])) - 1)
        self.update_desktop_status()
        self.show_box(self.current_box_index)
        self.rebuild_container_windows()
        self.refresh_file_sync_watches()
        show_info(self, "撤销", f"已撤销：{snapshot.get('label', '上一步操作')}")

    def autostart_enabled(self):
        return (
            AUTOSTART_SHORTCUT_PATH.exists()
            or LEGACY_AUTOSTART_SHORTCUT_PATH.exists()
            or self.autostart_run_key_enabled()
        )

    def autostart_command(self):
        script_path = APP_ROOT.resolve() / "run-desktop-assistant.vbs"
        return f'wscript.exe "{script_path}"'

    def autostart_run_key_enabled(self):
        if os.name != "nt":
            return False

        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_READ,
            ) as key:
                value, _value_type = winreg.QueryValueEx(key, AUTOSTART_RUN_VALUE_NAME)
                return str(APP_ROOT.resolve()).casefold() in str(value).casefold()
        except OSError:
            return False

    def refresh_autostart_if_enabled(self):
        if not self.autostart_enabled():
            return

        try:
            self.write_autostart_launcher()
        except OSError:
            return

    def autostart_python_path(self):
        executable = Path(sys.executable)
        candidates = []

        if executable.name.casefold() == "python.exe":
            candidates.append(executable.with_name("pythonw.exe"))
        candidates.append(executable)

        for command in ("pythonw", "python"):
            found = shutil.which(command)
            if found:
                candidates.append(Path(found))

        for candidate in candidates:
            if candidate.exists():
                return candidate

        return executable

    def write_autostart_launcher(self):
        app_dir = APP_ROOT.resolve()
        script_path = app_dir / "run-desktop-assistant.vbs"

        if not script_path.exists():
            raise OSError(f"启动脚本不存在：{script_path}")

        launcher = f'@echo off\r\ncd /d "{app_dir}"\r\nstart "" wscript.exe "{script_path}"\r\n'

        AUTOSTART_SHORTCUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        AUTOSTART_SHORTCUT_PATH.write_text(launcher, encoding="ascii")
        if LEGACY_AUTOSTART_SHORTCUT_PATH.exists():
            LEGACY_AUTOSTART_SHORTCUT_PATH.unlink()

        if os.name == "nt":
            import winreg

            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_SET_VALUE,
            ) as key:
                winreg.SetValueEx(key, AUTOSTART_RUN_VALUE_NAME, 0, winreg.REG_SZ, self.autostart_command())

    def remove_autostart_launcher(self):
        for path in (AUTOSTART_SHORTCUT_PATH, LEGACY_AUTOSTART_SHORTCUT_PATH):
            if path.exists():
                path.unlink()

        if os.name == "nt":
            import winreg

            try:
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Run",
                    0,
                    winreg.KEY_SET_VALUE,
                ) as key:
                    winreg.DeleteValue(key, AUTOSTART_RUN_VALUE_NAME)
            except OSError:
                pass

    def update_autostart_button_text(self):
        if hasattr(self, "autostart_button"):
            self.autostart_button.setText("取消自启" if self.autostart_enabled() else "开机自启")

    def toggle_autostart(self):
        if self.autostart_enabled():
            try:
                self.remove_autostart_launcher()
            except OSError as error:
                show_warning(self, "取消自启失败", str(error))
                return
            self.update_autostart_button_text()
            show_info(self, "开机自启", "已取消开机自启动。")
            return

        try:
            self.write_autostart_launcher()
        except OSError as error:
            show_warning(self, "开机自启失败", str(error))
            return

        self.update_autostart_button_text()
        show_info(self, "开机自启", "已开启开机自启动。下次开机后桌面助手会自动启动。")

    def show_container_windows(self):
        expected_keys = set()
        for member_indices in box_model.grouped_container_indices(self.config):
            key = box_model.group_key_for_indices(self.config, member_indices)
            expected_keys.add(key)
            window = self.container_windows.get(key)
            if window is None:
                window = CategoryContainer(self, member_indices)
                self.container_windows[key] = window
            else:
                window.member_indices = member_indices
                if window.box_index not in member_indices:
                    window.box_index = member_indices[0]
                window.container_key = key
            window.refresh()
            window.show()
            window.raise_()

        for key, window in list(self.container_windows.items()):
            if key not in expected_keys:
                window.ready_to_save_geometry = False
                window.close()
                del self.container_windows[key]

        self.update_container_button_text()

    def any_container_visible(self):
        return any(window.isVisible() for window in self.container_windows.values())

    def update_container_button_text(self):
        if hasattr(self, "container_button"):
            self.container_button.setText("隐藏容器" if self.any_container_visible() else "显示容器")

    def hide_container_windows(self):
        for window in self.container_windows.values():
            window.hide()
        self.update_container_button_text()

    def toggle_container_windows(self):
        if self.any_container_visible():
            self.hide_container_windows()
        else:
            self.show_container_windows()

    def save_layout(self, show_message=False):
        for window in self.container_windows.values():
            if window.isVisible():
                window.save_geometry()
        self.config["saved_layout"] = {
            "window": deepcopy(self.config.get("window", {})),
            "control_panel": deepcopy(self.config.get("control_panel", {})),
            "containers": deepcopy(self.config.get("containers", {})),
            "container_groups": deepcopy(self.config.get("container_groups", [])),
        }
        save_config(self.config)
        if show_message:
            show_info(self, "保存布局", "当前收纳盒位置和大小已经保存。")

    def apply_saved_layout(self):
        saved_layout = self.config.get("saved_layout")
        if not saved_layout:
            show_info(self, "应用布局", "还没有保存过布局。")
            return

        self.remember_state("应用保存布局")
        for key in ("window", "control_panel", "containers", "container_groups"):
            if key in saved_layout:
                self.config[key] = deepcopy(saved_layout[key])

        save_config(self.config)
        self.control_collapsed = bool(self.config.get("control_panel", {}).get("collapsed", False))
        self.apply_control_collapsed(self.control_collapsed, save=False)
        self.restore_window_position()
        self.rebuild_container_windows()
        self.show_box(self.current_box_index)
        show_info(self, "应用布局", "已应用上次保存的布局。")

    def refresh_container_windows(self):
        for window in self.container_windows.values():
            window.refresh()
        self.update_container_button_text()

    def snap_container_position(self, moving_window, target_position):
        neighbor_rects = [
            window.frameGeometry()
            for window in self.container_windows.values()
            if window is not moving_window and window.isVisible()
        ]

        screen = moving_window.screen() or QGuiApplication.primaryScreen()
        screen_rect = screen.availableGeometry() if screen else None
        return snapped_position(target_position, moving_window.size(), neighbor_rects, screen_rect)

    def snap_container_resize_geometry(self, moving_window, target_geometry, resize_edges, min_width, min_height):
        neighbor_rects = [
            window.frameGeometry()
            for window in self.container_windows.values()
            if window is not moving_window and window.isVisible()
        ]

        screen = moving_window.screen() or QGuiApplication.primaryScreen()
        screen_rect = screen.availableGeometry() if screen else None
        return snapped_resize_geometry(
            target_geometry,
            resize_edges,
            min_width,
            min_height,
            neighbor_rects,
            screen_rect,
        )

    def container_window_for_box(self, box_index):
        for window in self.container_windows.values():
            if box_index in window.member_indices:
                return window
        return None

    def merge_target_for_window(self, moving_window):
        moving_rect = moving_window.frameGeometry()
        best_window = None
        best_area = 0

        for window in self.container_windows.values():
            if window is moving_window or not window.isVisible():
                continue

            intersection = moving_rect.intersected(window.frameGeometry())
            area = intersection.width() * intersection.height()
            if area > best_area:
                best_area = area
                best_window = window

        return best_window if best_area >= 1800 else None

    def maybe_merge_container(self, moving_window):
        target_window = self.merge_target_for_window(moving_window)
        if not target_window:
            return False

        source_names = [
            self.config["boxes"][index].get("name", "未命名")
            for index in moving_window.member_indices
            if 0 <= index < len(self.config.get("boxes", []))
        ]
        target_names = [
            self.config["boxes"][index].get("name", "未命名")
            for index in target_window.member_indices
            if 0 <= index < len(self.config.get("boxes", []))
        ]

        dialog = MergeConfirmDialog(source_names, target_names, self)
        if dialog.exec() != QDialog.Accepted:
            return False

        target_geometry = target_window.geometry()
        target_key = target_window.container_key
        merged_indices = box_model.merge_container_groups(self.config, moving_window.box_index, target_window.box_index)
        if not merged_indices:
            return False

        merged_key = box_model.group_key_for_indices(self.config, merged_indices)
        containers = self.config.setdefault("containers", {})
        target_settings = containers.get(target_key, {})
        containers.pop(moving_window.container_key, None)
        containers.pop(target_key, None)
        containers[merged_key] = {
            **target_settings,
            "x": target_geometry.x(),
            "y": target_geometry.y(),
            "width": target_geometry.width(),
            "height": target_geometry.height(),
            "collapsed": False,
            "expanded_width": target_geometry.width(),
            "expanded_height": max(target_geometry.height(), 230),
        }

        save_config(self.config)
        self.rebuild_container_windows()
        return True

    def shift_container_settings_after_removed(self, removed_index):
        old_settings = self.config.get("containers", {})
        new_settings = {}

        for key, value in old_settings.items():
            try:
                index = int(key)
            except ValueError:
                new_settings[key] = value
                continue

            if index < removed_index:
                new_settings[str(index)] = value
            elif index > removed_index:
                new_settings[str(index - 1)] = value

        self.config["containers"] = new_settings

    def rebuild_container_windows(self):
        for window in self.container_windows.values():
            window.ready_to_save_geometry = False
            window.close()
        self.container_windows = {}
        self.show_container_windows()

    def detach_container_tab(self, source_window, box_index, global_pos):
        if box_index not in source_window.member_indices:
            return

        source_key = source_window.container_key
        source_geometry = source_window.geometry()
        remaining_indices = box_model.detach_box_from_group(self.config, box_index)
        if not remaining_indices and len(source_window.member_indices) <= 1:
            return

        detached_key = box_model.group_key_for_indices(self.config, [box_index])
        containers = self.config.setdefault("containers", {})
        containers[detached_key] = {
            "x": global_pos.x() - source_geometry.width() // 2,
            "y": global_pos.y() - 20,
            "width": source_geometry.width(),
            "height": source_geometry.height(),
            "collapsed": False,
            "expanded_width": source_geometry.width(),
            "expanded_height": max(source_geometry.height(), 230),
        }

        if remaining_indices:
            remaining_key = box_model.group_key_for_indices(self.config, remaining_indices)
            containers[remaining_key] = {
                **containers.get(source_key, {}),
                "x": source_geometry.x(),
                "y": source_geometry.y(),
                "width": source_geometry.width(),
                "height": source_geometry.height(),
                "collapsed": source_window.is_collapsed(),
                "expanded_width": source_window.expanded_size.width(),
                "expanded_height": source_window.expanded_size.height(),
            }
        if source_key not in {detached_key, box_model.group_key_for_indices(self.config, remaining_indices)}:
            containers.pop(source_key, None)

        save_config(self.config)
        self.rebuild_container_windows()
        self.show_box(self.current_box_index)

    def dissolve_box(self, box_index):
        boxes = self.config.get("boxes", [])
        if not 0 <= box_index < len(boxes):
            return

        box = boxes[box_index]
        box_name = box.get("name", "未命名")
        app_count = len(box.get("apps", []))

        if box_name == "其他":
            detail = f"会移除“其他”收纳盒，并清掉里面 {app_count} 个项目的归类记录。"
        elif any(other_box.get("name") == "其他" for other_box in boxes):
            detail = f"会把“{box_name}”里的 {app_count} 个项目移到“其他”，然后移除这个收纳盒。"
        else:
            detail = f"会移除“{box_name}”收纳盒，并清掉里面 {app_count} 个项目的归类记录。"

        if not ask_confirmation(self, "解散收纳盒", f"确定要解散“{box_name}”吗？\n\n{detail}"):
            return

        self.remember_state(f"解散收纳盒“{box_name}”")
        result = box_model.dissolve_box(self.config, box_index)
        if not result.get("ok"):
            show_warning(self, "解散失败", result.get("message", "无法解散这个收纳盒。"))
            return

        if result.get("removed"):
            self.shift_container_settings_after_removed(box_index)

        save_config(self.config)
        self.current_box_index = ALL_BOXES_VIEW_INDEX
        self.update_desktop_status()
        self.show_box(ALL_BOXES_VIEW_INDEX)

        if result.get("removed"):
            self.rebuild_container_windows()
        else:
            window = self.container_window_for_box(box_index)
            if window:
                window.refresh()
            self.refresh_container_windows()

    def today_key(self):
        return date.today().isoformat()

    def today_tasks(self):
        return self.config.setdefault("tasks", {}).setdefault(self.today_key(), [])

    def add_today_task(self, text):
        text = text.strip()
        if not text:
            return

        self.today_tasks().append({"text": text, "done": False})
        save_config(self.config)
        self.show_box(TASK_VIEW_INDEX)
        self.notify_pet_task_update()

    def set_today_task_done(self, task_index, done):
        tasks = self.today_tasks()
        if not 0 <= task_index < len(tasks):
            return

        tasks[task_index]["done"] = done
        save_config(self.config)
        self.show_box(TASK_VIEW_INDEX)
        self.notify_pet_task_update()

    def delete_today_task(self, task_index):
        tasks = self.today_tasks()
        if not 0 <= task_index < len(tasks):
            return

        tasks.pop(task_index)
        save_config(self.config)
        self.show_box(TASK_VIEW_INDEX)
        self.notify_pet_task_update()

    def notify_pet_task_update(self):
        if self.pet_window and self.pet_window.isVisible():
            self.pet_window.show_task_hint()

    def add_container(self):
        name, accepted = ask_text(self, "添加容器", "新容器名称：")
        if not accepted:
            return

        name = name.strip()
        if not name:
            return

        if any(box.get("name") == name for box in self.config.get("boxes", [])):
            show_info(self, "添加容器", "已经有同名容器了。")
            return

        removed_defaults = self.config.setdefault("removed_default_boxes", [])
        if name in removed_defaults:
            removed_defaults.remove(name)

        self.remember_state(f"添加容器“{name}”")
        self.config.setdefault("boxes", []).append({"name": name, "apps": []})
        save_config(self.config)
        self.update_desktop_status()
        self.show_box(ALL_BOXES_VIEW_INDEX)
        self.show_container_windows()

    def show_system_item_menu(self, *_args):
        boxes = self.config.get("boxes", [])
        if not boxes:
            show_info(self, "添加系统图标", "请先添加一个容器。")
            return

        menu = QMenu(self)
        menu.setStyleSheet(POPUP_MENU_STYLE)
        for item in SYSTEM_ITEMS:
            item_menu = menu.addMenu(item["name"])
            item_menu.setStyleSheet(POPUP_MENU_STYLE)
            for box_index, box in enumerate(boxes):
                action = QAction(box.get("name", "未命名"), self)
                action.triggered.connect(lambda checked=False, value=item, index=box_index: self.add_system_item_to_box(index, value))
                item_menu.addAction(action)
        menu.exec(self.system_item_button.mapToGlobal(self.system_item_button.rect().bottomLeft()))

    def add_system_item_to_box(self, target_box_index, item):
        self.remember_state(f"添加系统图标“{item['name']}”")
        if box_model.add_app_entry(self.config, target_box_index, item):
            save_config(self.config)
            self.show_box(self.current_box_index)
            self.refresh_container_windows()
            if set_system_desktop_icon_hidden(item.get("path", ""), True):
                show_info(self, "添加系统图标", f"已添加“{item['name']}”，并隐藏了桌面上的系统图标。")
            else:
                show_info(self, "添加系统图标", f"已添加“{item['name']}”。")
        else:
            self.undo_stack.pop()

    def clean_collected_desktop_items(self):
        hidden_system_names = []
        boxed_system_paths = set()
        reference_desktop_names = []

        for box in self.config.get("boxes", []):
            for app in box.get("apps", []):
                path = app.get("path", "")
                system_item = system_item_by_path(path)
                if system_item:
                    boxed_system_paths.add(path.casefold())
                    if set_system_desktop_icon_hidden(path, True):
                        hidden_system_names.append(system_item.get("name", app.get("name", "系统图标")))
                    continue

                if app.get("kind") == "reference" and self.is_desktop_path(path):
                    reference_desktop_names.append(app.get("name") or Path(path).name)

        lines = []
        if hidden_system_names:
            unique_names = list(dict.fromkeys(hidden_system_names))
            lines.append("已隐藏桌面系统图标：" + "、".join(unique_names))

        unboxed_shortcuts = self.unboxed_hidden_shortcuts()
        if unboxed_shortcuts:
            names = [path.stem if path.is_file() else path.name for path in unboxed_shortcuts]
            lines.append(f"隐藏但未放进收纳盒的项目 {len(names)} 个：" + "、".join(names[:12]))

        hidden_unboxed_names = [
            item["name"]
            for item in SYSTEM_ITEMS
            if item["path"].casefold() not in boxed_system_paths and system_desktop_icon_hidden(item["path"])
        ]
        if hidden_unboxed_names:
            lines.append(
                f"隐藏但未放进收纳盒的系统图标 {len(hidden_unboxed_names)} 个："
                + "、".join(hidden_unboxed_names)
            )

        if reference_desktop_names:
            unique_names = list(dict.fromkeys(reference_desktop_names))
            lines.append(
                "这些是引用收纳，真实文件夹仍在桌面，不能自动隐藏或删除："
                + "、".join(unique_names)
            )
            lines.append("如果要桌面彻底看不到它们，需要把真实文件夹移出桌面，再同步一次。")

        if not lines:
            lines.append("没有找到需要清理的桌面系统图标或引用文件夹。")

        self.update_desktop_status()
        show_info(self, "清理桌面", "\n\n".join(lines))

    def is_desktop_path(self, path):
        if not path:
            return False
        return any(is_inside_folder(path, folder) for folder in desktop_dirs())

    def focus_container_for_box(self, box_index):
        self.show_container_windows()
        window = self.container_window_for_box(box_index)
        if not window:
            return

        window.set_active_box(box_index)
        window.show()
        window.raise_()
        self.update_container_button_text()
        if self.current_box_index == ALL_BOXES_VIEW_INDEX:
            self.show_box(ALL_BOXES_VIEW_INDEX)

    def hide_container_for_box(self, box_index):
        window = self.container_window_for_box(box_index)
        if window:
            window.hide()
        self.update_container_button_text()
        if self.current_box_index == ALL_BOXES_VIEW_INDEX:
            self.show_box(ALL_BOXES_VIEW_INDEX)

    def toggle_container_fold_for_box(self, box_index):
        self.focus_container_for_box(box_index)
        window = self.container_window_for_box(box_index)
        if window:
            window.set_active_box(box_index)
            window.toggle_collapsed()
        if self.current_box_index == ALL_BOXES_VIEW_INDEX:
            self.show_box(ALL_BOXES_VIEW_INDEX)

    def rebuild_box_buttons(self):
        while self.box_list.count() > 1:
            item = self.box_list.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        total_count = sum(len(box.get("apps", [])) for box in self.config.get("boxes", []))
        task_count = len(self.today_tasks())
        task_done = sum(1 for task in self.today_tasks() if task.get("done"))

        task_button = QPushButton(f"任务  {task_done}/{task_count}")
        task_button.setFixedHeight(42)
        task_button.setObjectName("activeBoxButton" if self.current_box_index == TASK_VIEW_INDEX else "boxButton")
        task_button.clicked.connect(lambda checked=False: self.show_box(TASK_VIEW_INDEX))
        self.box_list.insertWidget(0, task_button)

        overview_button = QPushButton(f"全部容器  {total_count}")
        overview_button.setFixedHeight(42)
        overview_button.setObjectName("activeBoxButton" if self.current_box_index == ALL_BOXES_VIEW_INDEX else "boxButton")
        overview_button.clicked.connect(lambda checked=False: self.show_box(ALL_BOXES_VIEW_INDEX))
        self.box_list.insertWidget(1, overview_button)

    def app_grid_columns(self, item_width, minimum=1, maximum=4):
        available_width = max(1, self.app_area.viewport().width() - 18)
        return max(minimum, min(maximum, available_width // item_width))

    def show_box(self, index):
        boxes = self.config.get("boxes", [])

        if index == TASK_VIEW_INDEX:
            self.current_box_index = TASK_VIEW_INDEX
            self.clear_app_grid()
            self.rebuild_box_buttons()
            self.show_tasks_page()
            return

        if index == ALL_BOXES_VIEW_INDEX:
            self.current_box_index = ALL_BOXES_VIEW_INDEX
            self.clear_app_grid()
            self.rebuild_box_buttons()
            self.show_all_boxes()
            return

        if not boxes:
            return

        self.current_box_index = max(0, min(index, len(boxes) - 1))
        self.clear_app_grid()
        self.rebuild_box_buttons()

        apps = boxes[self.current_box_index].get("apps", [])
        if not apps:
            empty = QLabel("这个收纳盒还是空的")
            empty.setObjectName("titleLabel")
            empty.setAlignment(Qt.AlignCenter)
            self.app_grid.addWidget(empty, 0, 0)
            return

        view_mode = self.box_view_mode(self.current_box_index)
        columns = 1 if view_mode == "list" else self.app_grid_columns(132, 1, 5)
        for index, app in enumerate(apps):
            name = app.get("name", "未命名")
            path = app.get("path", "")
            button = self.create_app_button(name, path, self.current_box_index, index, view_mode)
            if view_mode == "list":
                self.app_grid.addWidget(button, index, 0)
            else:
                self.app_grid.addWidget(button, index // columns, index % columns)

    def show_all_boxes(self):
        boxes = self.config.get("boxes", [])
        row = 0
        manager_title = QLabel("收纳盒管理")
        manager_title.setObjectName("sectionTitle")
        columns = self.app_grid_columns(280, 1, 5)
        self.app_grid.addWidget(manager_title, row, 0, 1, columns)
        row += 1

        if not boxes:
            empty = QLabel("还没有收纳盒")
            empty.setObjectName("titleLabel")
            empty.setAlignment(Qt.AlignCenter)
            self.app_grid.addWidget(empty, row, 0, 1, columns)
            return

        card_index = 0
        for box_index, box in enumerate(boxes):
            card = self.create_box_manager_card(box_index, box)
            self.app_grid.addWidget(card, row + card_index // columns, card_index % columns)
            card_index += 1

    def show_tasks_page(self):
        self.app_grid.addWidget(self.create_task_panel(), 0, 0, 1, 2)

    def create_task_panel(self):
        panel = QFrame()
        panel.setObjectName("taskPanel")
        layout = QVBoxLayout()
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("今日任务")
        title.setObjectName("cardTitle")
        tasks = self.today_tasks()
        done_count = sum(1 for task in tasks if task.get("done"))
        meta = QLabel(f"{done_count}/{len(tasks)} 已完成")
        meta.setObjectName("taskMeta")
        header.addWidget(title)
        header.addStretch()
        header.addWidget(meta)
        layout.addLayout(header)

        input_row = QHBoxLayout()
        task_input = QLineEdit()
        task_input.setObjectName("taskInput")
        task_input.setPlaceholderText("写下今天要做的事")
        add_button = QPushButton("添加")
        add_button.setObjectName("cardButton")
        add_button.clicked.connect(lambda checked=False, line=task_input: self.add_today_task(line.text()))
        task_input.returnPressed.connect(lambda line=task_input: self.add_today_task(line.text()))
        input_row.addWidget(task_input, 1)
        input_row.addWidget(add_button)
        layout.addLayout(input_row)

        if not tasks:
            empty = QLabel("今天还没有任务。")
            empty.setObjectName("taskMeta")
            layout.addWidget(empty)
        else:
            for task_index, task in enumerate(tasks):
                row = QFrame()
                row.setObjectName("taskRow")
                row_layout = QHBoxLayout()
                row_layout.setContentsMargins(8, 5, 8, 5)
                checkbox = QCheckBox(task.get("text", "未命名任务"))
                checkbox.setChecked(bool(task.get("done")))
                checkbox.stateChanged.connect(
                    lambda state, i=task_index: self.set_today_task_done(
                        i,
                        state in (Qt.CheckState.Checked, Qt.CheckState.Checked.value),
                    )
                )
                delete_button = QPushButton("删除")
                delete_button.setObjectName("cardButton")
                delete_button.clicked.connect(lambda checked=False, i=task_index: self.delete_today_task(i))
                row_layout.addWidget(checkbox, 1)
                row_layout.addWidget(delete_button)
                row.setLayout(row_layout)
                layout.addWidget(row)

        panel.setLayout(layout)
        return panel

    def create_box_manager_card(self, box_index, box):
        apps = box.get("apps", [])
        window = self.container_window_for_box(box_index)
        visible = bool(window and window.isVisible())
        grouped = box_model.group_indices_for_box(self.config, box_index)
        group_names = [
            self.config["boxes"][index].get("name", "未命名")
            for index in grouped
            if index != box_index and 0 <= index < len(self.config.get("boxes", []))
        ]

        card = QFrame()
        card.setObjectName("boxSection")
        layout = QVBoxLayout()
        layout.setContentsMargins(10, 8, 10, 10)
        layout.setSpacing(8)

        title_row = QHBoxLayout()
        title = QLabel(box.get("name", "未命名"))
        title.setObjectName("cardTitle")
        meta = QLabel(f"{len(apps)} 个 · {'显示中' if visible else '已隐藏'}")
        meta.setObjectName("cardMeta")
        title_row.addWidget(title)
        title_row.addStretch()
        title_row.addWidget(meta)
        layout.addLayout(title_row)

        if group_names:
            group_label = QLabel("融合：" + "、".join(group_names))
            group_label.setObjectName("cardMeta")
            layout.addWidget(group_label)

        button_row = QHBoxLayout()
        show_button = QPushButton("定位")
        show_button.setObjectName("cardButton")
        show_button.clicked.connect(lambda checked=False, i=box_index: self.focus_container_for_box(i))
        hide_button = QPushButton("隐藏")
        hide_button.setObjectName("cardButton")
        hide_button.clicked.connect(lambda checked=False, i=box_index: self.hide_container_for_box(i))
        fold_button = QPushButton("折叠")
        fold_button.setObjectName("cardButton")
        fold_button.clicked.connect(lambda checked=False, i=box_index: self.toggle_container_fold_for_box(i))
        view_button = QPushButton("列表" if self.box_view_mode(box_index) == "grid" else "图标")
        view_button.setObjectName("cardButton")
        view_button.clicked.connect(lambda checked=False, i=box_index: self.toggle_box_view_mode(i))
        apps_button = QPushButton("软件")
        apps_button.setObjectName("cardButton")
        apps_button.clicked.connect(lambda checked=False, i=box_index: self.show_box(i))
        dissolve_button = QPushButton("解散")
        dissolve_button.setObjectName("cardButton")
        dissolve_button.clicked.connect(lambda checked=False, i=box_index: self.dissolve_box(i))

        for button in (show_button, hide_button, fold_button, view_button, apps_button, dissolve_button):
            button_row.addWidget(button)
        layout.addLayout(button_row)

        card.setLayout(layout)
        return card

    def box_view_mode(self, box_index):
        boxes = self.config.get("boxes", [])
        if not 0 <= box_index < len(boxes):
            return "grid"
        return "list" if boxes[box_index].get("view_mode") == "list" else "grid"

    def toggle_box_view_mode(self, box_index):
        boxes = self.config.get("boxes", [])
        if not 0 <= box_index < len(boxes):
            return

        boxes[box_index]["view_mode"] = "grid" if self.box_view_mode(box_index) == "list" else "list"
        save_config(self.config)
        self.show_box(self.current_box_index)
        self.refresh_container_windows()

    def create_app_button(self, name, path, box_index, app_index, view_mode=None):
        view_mode = view_mode or self.box_view_mode(box_index)
        display_name = name
        if view_mode == "list":
            detail = self.app_detail_text(path)
            display_name = f"{name}\n{detail}" if detail else name

        button = AppButton(
            display_name,
            path,
            box_index,
            app_index,
            self.handle_app_dragged_out,
            self.show_app_menu,
            view_mode,
        )
        button.setObjectName("appRowButton" if view_mode == "list" else "appButton")
        button.setToolTip(path)
        button.setIcon(self.icon_for_shortcut(path))
        button.clicked.connect(lambda checked=False, target=path: self.open_target(target))
        return button

    def app_detail_text(self, path):
        if not path:
            return ""
        if str(path).casefold().startswith("shell:"):
            return "系统图标"

        target = Path(path)
        if target.exists():
            if target.is_dir():
                return f"文件夹 · {target}"
            suffix = target.suffix.upper().lstrip(".") or "文件"
            return f"{suffix} · {target.parent}"
        return str(path)

    def icon_for_shortcut(self, path):
        system_item = system_item_by_path(path)
        if system_item:
            if system_item.get("icon") == "computer":
                return self.icon_provider.icon(QFileIconProvider.Computer)
            if system_item.get("icon") == "trash":
                return self.icon_provider.icon(QFileIconProvider.Trashcan)
            return self.icon_provider.icon(QFileIconProvider.Folder)

        shortcut_path = Path(path)
        if shortcut_path.suffix.casefold() == ".url":
            icon_path = icon_file_from_url(shortcut_path)
            if icon_path and Path(icon_path).exists():
                return QIcon(icon_path)

        return self.icon_provider.icon(QFileInfo(path))

    def move_app(self, source_box_index, source_app_index, target_box_index):
        self.remember_state("移动项目")
        if not box_model.move_app(self.config, source_box_index, source_app_index, target_box_index):
            self.undo_stack.pop()
            return

        save_config(self.config)
        self.current_box_index = target_box_index if self.current_box_index >= 0 else self.current_box_index
        self.show_box(self.current_box_index)
        self.refresh_container_windows()

    def handle_app_dragged_out(self, source_box_index, source_app_index):
        self.remember_state("从收纳盒移除项目")
        if not box_model.remove_app(self.config, source_box_index, source_app_index):
            self.undo_stack.pop()
            return

        save_config(self.config)
        self.update_desktop_status()
        self.show_box(self.current_box_index)
        self.refresh_container_windows()

    def show_app_menu(self, box_index, app_index, global_pos):
        boxes = self.config.get("boxes", [])
        if not 0 <= box_index < len(boxes):
            return
        apps = boxes[box_index].get("apps", [])
        if not 0 <= app_index < len(apps):
            return

        app = apps[app_index]
        path = app.get("path", "")
        menu = QMenu(self)
        menu.setStyleSheet(POPUP_MENU_STYLE)

        open_action = QAction("打开", self)
        open_action.triggered.connect(lambda checked=False, target=path: self.open_target(target))
        menu.addAction(open_action)

        reveal_action = QAction("打开所在位置", self)
        reveal_action.setEnabled(self.can_reveal_path(path))
        reveal_action.triggered.connect(lambda checked=False, target=path: self.open_containing_folder(target))
        menu.addAction(reveal_action)

        menu.addSeparator()

        remove_action = QAction("从收纳盒移除", self)
        remove_action.triggered.connect(lambda checked=False, b=box_index, a=app_index: self.remove_app_from_box(b, a))
        menu.addAction(remove_action)

        delete_action = QAction("删除（移入回收站）", self)
        delete_action.setEnabled(self.can_delete_app(app))
        delete_action.triggered.connect(lambda checked=False, b=box_index, a=app_index: self.delete_app_file(b, a))
        menu.addAction(delete_action)

        menu.exec(global_pos)

    def can_reveal_path(self, path):
        if not path or str(path).casefold().startswith("shell:"):
            return False
        return Path(path).exists()

    def open_containing_folder(self, path):
        target = Path(path)
        if not target.exists():
            show_warning(self, "打开失败", "文件不存在。")
            return
        try:
            folder = target if target.is_dir() else target.parent
            os.startfile(str(folder))
        except Exception as error:
            show_warning(self, "打开失败", str(error))

    def can_delete_app(self, app):
        if app.get("kind") == "reference":
            return False

        path = app.get("path", "")
        if not path or str(path).casefold().startswith("shell:"):
            return False

        target = Path(path)
        if not target.exists():
            return False

        return not is_inside_folder(APP_ROOT, target) and not is_inside_folder(target, APP_ROOT)

    def remove_app_from_box(self, box_index, app_index):
        self.remember_state("从收纳盒移除项目")
        if not box_model.remove_app(self.config, box_index, app_index):
            self.undo_stack.pop()
            return

        save_config(self.config)
        self.update_desktop_status()
        self.show_box(self.current_box_index)
        self.refresh_container_windows()

    def delete_app_file(self, box_index, app_index):
        boxes = self.config.get("boxes", [])
        if not 0 <= box_index < len(boxes):
            return
        apps = boxes[box_index].get("apps", [])
        if not 0 <= app_index < len(apps):
            return

        app = apps[app_index]
        name = app.get("name", "这个项目")
        path = app.get("path", "")
        if not self.can_delete_app(app):
            show_warning(self, "不能删除", "这个项目不能从收纳盒里删除真实文件。")
            return

        if not ask_confirmation(self, "删除真实文件", f"确定要把“{name}”移入回收站吗？\n\n{path}"):
            return

        self.remember_state(f"删除“{name}”")
        ok, message = move_to_recycle_bin(path)
        if not ok:
            self.undo_stack.pop()
            show_warning(self, "删除失败", message)
            return

        box_model.remove_app(self.config, box_index, app_index)
        save_config(self.config)
        self.update_desktop_status()
        self.show_box(self.current_box_index)
        self.refresh_container_windows()

    def add_app_to_box(self, target_box_index, shortcut_path, previous_path=None):
        box_model.add_app(self.config, target_box_index, shortcut_path, previous_path)

    def add_external_paths_to_box(self, target_box_index, paths):
        if not 0 <= target_box_index < len(self.config.get("boxes", [])):
            return ["目标分类不存在"]

        SHORTCUT_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        if self.file_sync_service:
            self.file_sync_service.pause()
        thread = ExternalPathImportThread(target_box_index, paths, self)
        progress_dialog = ImportProgressDialog(self)
        self.file_operation_threads.append(thread)
        self.file_operation_dialogs[thread] = progress_dialog
        thread.progress.connect(progress_dialog.set_progress)
        thread.completed.connect(self.finish_external_paths_import)
        thread.finished.connect(lambda t=thread: self.cleanup_file_operation_thread(t))
        progress_dialog.cancel_requested.connect(thread.cancel)
        progress_dialog.show()
        thread.start()
        self.desktop_status_label.setText(f"正在后台收纳 {len(paths)} 个项目...")
        return []

    def cleanup_file_operation_thread(self, thread):
        if thread in self.file_operation_threads:
            self.file_operation_threads.remove(thread)
        progress_dialog = self.file_operation_dialogs.pop(thread, None)
        if progress_dialog:
            progress_dialog.finish_and_close()
            progress_dialog.deleteLater()
        if not self.file_operation_threads and self.file_sync_service:
            self.file_sync_service.resume()
        thread.deleteLater()

    def finish_external_paths_import(self, target_box_index, entries, failed, cancelled=False):
        if not 0 <= target_box_index < len(self.config.get("boxes", [])):
            failed = list(failed)
            failed.insert(0, "目标分类不存在")
            entries = []

        if entries:
            self.remember_state("后台收纳项目")

        for entry in entries:
            if isinstance(entry, dict):
                box_model.add_app_entry(self.config, target_box_index, entry)
                continue

            target, previous_path = entry
            self.add_app_to_box(
                target_box_index,
                Path(target),
                Path(previous_path) if previous_path else None,
            )

        save_config(self.config)
        self.update_desktop_status()
        self.show_box(self.current_box_index)
        self.refresh_container_windows()
        self.refresh_file_sync_watches()

        if cancelled:
            self.desktop_status_label.setText(f"已取消后台收纳，已完成 {len(entries)} 个项目")
            return

        if failed:
            show_warning(self, "收纳完成，但有失败项", "\n".join(failed[:8]))

    def clear_app_grid(self):
        while self.app_grid.count():
            item = self.app_grid.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

    def open_target(self, path):
        if not path:
            show_warning(self, "错误", "这个快捷方式没有路径")
            return

        path = os.path.expandvars(os.path.expanduser(path))

        try:
            if path.casefold().startswith("shell:"):
                os.startfile(path)
                return
            os.startfile(path)
        except Exception as error:
            show_warning(self, "打开失败", f"无法打开：\n{path}\n\n错误信息：\n{error}")

    def restart_application(self):
        self.code_reload_service.restart()

    def refresh_file_sync_watches(self):
        if self.file_sync_service:
            self.file_sync_service.refresh_watches()

    def sync_desktop(self, show_message=False):
        self.file_sync_service.sync(show_message=show_message)

    def rescan_desktop(self):
        self.sync_desktop(show_message=False)

    def collect_desktop_shortcuts(self):
        shortcuts = []
        for folder in desktop_dirs():
            shortcuts.extend(sorted(shortcut_files(folder, include_all=True), key=lambda item: item.name.casefold()))

        if not shortcuts:
            show_info(self, "收纳桌面项目", "桌面上没有可收纳的项目。")
            return

        category_names = [box.get("name", "未命名") for box in self.config.get("boxes", [])]
        if not category_names:
            show_info(self, "收纳桌面项目", "请先添加一个容器，再收纳桌面项目。")
            return

        dialog = ShortcutSelectionDialog(
            "收纳桌面项目",
            "选择要收纳的桌面图标、文件或文件夹，并选择它们要放进哪个分类容器。",
            shortcuts,
            "收纳选中",
            self,
            category_names,
        )
        if dialog.exec() != QDialog.Accepted:
            return

        selected_shortcuts = dialog.selected_shortcuts()
        target_box_index = dialog.selected_category_index()
        SHORTCUT_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        self.refresh_file_sync_watches()
        moved = 0
        failed = []
        if selected_shortcuts:
            self.remember_state("收纳桌面项目")

        for source in selected_shortcuts:
            try:
                target = unique_path(SHORTCUT_STORAGE_DIR, source.name)
                shutil.move(str(source), str(target))
                self.add_app_to_box(target_box_index, target, source)
                moved += 1
            except Exception as error:
                failed.append(f"{source.name}: {error}")

        save_config(self.config)
        self.update_desktop_status()
        self.show_box(self.current_box_index)
        self.refresh_container_windows()

        if failed:
            show_warning(
                self,
                "收纳完成，但有失败项",
                f"已收纳 {moved} 个项目。\n\n失败项：\n" + "\n".join(failed[:8]),
            )
        else:
            show_info(self, "收纳完成", f"已收纳 {moved} 个桌面项目。")

    def restore_desktop_shortcuts(self):
        if not SHORTCUT_STORAGE_DIR.exists():
            show_info(self, "恢复桌面项目", "还没有收纳过的项目。")
            return

        shortcuts = sorted(shortcut_files(SHORTCUT_STORAGE_DIR, include_all=True), key=lambda item: item.name.casefold())
        if not shortcuts:
            show_info(self, "恢复桌面项目", "还没有收纳过的项目。")
            return

        desktop = Path.home() / "Desktop"
        desktop.mkdir(parents=True, exist_ok=True)

        dialog = ShortcutSelectionDialog(
            "恢复桌面项目",
            "选择要恢复到桌面的项目。",
            shortcuts,
            "恢复选中",
            self,
        )
        if dialog.exec() != QDialog.Accepted:
            return

        selected_shortcuts = dialog.selected_shortcuts()
        moved = 0
        failed = []
        if selected_shortcuts:
            self.remember_state("恢复桌面项目")
        for source in selected_shortcuts:
            try:
                target = unique_path(desktop, source.name)
                shutil.move(str(source), str(target))
                moved += 1
            except Exception as error:
                failed.append(f"{source.name}: {error}")

        self.rescan_desktop()

        if failed:
            show_warning(
                self,
                "恢复完成，但有失败项",
                f"已恢复 {moved} 个项目。\n\n失败项：\n" + "\n".join(failed[:8]),
            )
        else:
            show_info(self, "恢复完成", f"已恢复 {moved} 个项目到桌面。")

    def open_config_file(self):
        try:
            os.startfile(str(CONFIG_PATH))
        except Exception as error:
            show_warning(self, "错误", str(error))

    def reload_config(self):
        self.config = load_config()
        if self.current_box_index >= 0:
            self.current_box_index = min(self.current_box_index, len(self.config.get("boxes", [])) - 1)
        self.update_desktop_status()
        self.show_box(self.current_box_index)
        self.refresh_container_windows()
        self.refresh_file_sync_watches()

    def restore_window_position(self):
        window_cfg = self.config.get("window", {})

        width = int(window_cfg.get("width", 680))
        height = int(window_cfg.get("height", 460))
        x_ratio = float(window_cfg.get("x_ratio", 0.72))
        y_ratio = float(window_cfg.get("y_ratio", 0.18))

        screen = QGuiApplication.primaryScreen()
        if not screen:
            self.resize(width, height)
            return

        geo = screen.availableGeometry()
        width = min(max(width, self.MIN_WIDTH), geo.width())
        height = min(max(height, self.minimum_control_height()), geo.height())

        x = geo.left() + int((geo.width() - width) * x_ratio)
        y = geo.top() + int((geo.height() - height) * y_ratio)
        x = max(geo.left(), min(x, geo.right() - width))
        y = max(geo.top(), min(y, geo.bottom() - height))

        self.resize(width, height)
        self.move(x, y)

    def save_window_position(self):
        if self.isFullScreen():
            return

        screen = QGuiApplication.primaryScreen()
        if not screen:
            return

        geo = screen.availableGeometry()
        existing_window = self.config.get("window", {})
        if self.control_collapsed:
            width = self.width()
            height = int(existing_window.get("height", 460))
        else:
            width = self.width()
            height = self.height()
        max_x_space = max(1, geo.width() - width)
        max_y_space = max(1, geo.height() - height)

        self.config["window"] = {
            "width": width,
            "height": height,
            "x_ratio": max(0, min(1, (self.x() - geo.left()) / max_x_space)),
            "y_ratio": max(0, min(1, (self.y() - geo.top()) / max_y_space)),
        }
        save_config(self.config)

    def handle_screen_changed(self):
        self.restore_window_position()

    def minimum_control_height(self):
        if self.control_collapsed:
            return self.title_bar.sizeHint().height() + 28
        return self.MIN_HEIGHT

    def edges_at_global_pos(self, global_pos):
        local_pos = self.mapFromGlobal(global_pos)
        edges = set()

        if local_pos.x() <= self.RESIZE_MARGIN:
            edges.add("left")
        elif local_pos.x() >= self.width() - self.RESIZE_MARGIN:
            edges.add("right")

        if not self.control_collapsed:
            if local_pos.y() <= self.RESIZE_MARGIN:
                edges.add("top")
            elif local_pos.y() >= self.height() - self.RESIZE_MARGIN:
                edges.add("bottom")

        return edges

    def update_resize_cursor(self, global_pos):
        if self.dragging or self.resizing:
            return

        edges = self.edges_at_global_pos(global_pos)
        if {"left", "top"} <= edges or {"right", "bottom"} <= edges:
            self.setCursor(Qt.SizeFDiagCursor)
        elif {"right", "top"} <= edges or {"left", "bottom"} <= edges:
            self.setCursor(Qt.SizeBDiagCursor)
        elif "left" in edges or "right" in edges:
            self.setCursor(Qt.SizeHorCursor)
        elif "top" in edges or "bottom" in edges:
            self.setCursor(Qt.SizeVerCursor)
        else:
            self.unsetCursor()

    def begin_resize(self, global_pos):
        self.resize_edges = self.edges_at_global_pos(global_pos)
        if not self.resize_edges:
            return False

        self.resizing = True
        self.resize_start_position = global_pos
        self.resize_start_geometry = self.geometry()
        return True

    def resize_to_global_pos(self, global_pos):
        if not self.resizing or not self.resize_start_geometry:
            return

        delta = global_pos - self.resize_start_position
        start = self.resize_start_geometry
        x = start.x()
        y = start.y()
        width = start.width()
        height = start.height()
        min_height = self.minimum_control_height()

        if "left" in self.resize_edges:
            x = start.x() + delta.x()
            width = start.width() - delta.x()
            if width < self.MIN_WIDTH:
                width = self.MIN_WIDTH
                x = start.x() + start.width() - self.MIN_WIDTH

        if "right" in self.resize_edges:
            width = max(self.MIN_WIDTH, start.width() + delta.x())

        if "top" in self.resize_edges:
            y = start.y() + delta.y()
            height = start.height() - delta.y()
            if height < min_height:
                height = min_height
                y = start.y() + start.height() - min_height

        if "bottom" in self.resize_edges:
            height = max(min_height, start.height() + delta.y())

        if self.control_collapsed:
            height = min_height

        self.setGeometry(QRect(x, y, width, height))

    def finish_resize(self):
        if not self.resizing:
            return

        self.resizing = False
        self.resize_edges = set()
        self.resize_start_geometry = None
        self.save_window_position()
        self.unsetCursor()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Leave and not self.resizing and not self.dragging:
            self.unsetCursor()

        if event.type() == QEvent.Type.MouseMove:
            global_pos = event.globalPosition().toPoint()
            if self.resizing:
                self.resize_to_global_pos(global_pos)
                return True
            if self.dragging and event.buttons() & Qt.LeftButton:
                self.move(global_pos - self.drag_position)
                return True
            self.update_resize_cursor(global_pos)

        if event.type() == QEvent.Type.MouseButtonPress:
            if event.button() == Qt.LeftButton and self.begin_resize(event.globalPosition().toPoint()):
                event.accept()
                return True
            if watched in (self.title_bar, self.title_label) and event.button() == Qt.LeftButton:
                self.dragging = True
                self.drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                event.accept()
                return True

        if event.type() == QEvent.Type.MouseButtonRelease:
            if self.resizing:
                self.finish_resize()
                event.accept()
                return True
            if self.dragging:
                self.dragging = False
                self.save_window_position()
                event.accept()
                return True

        return super().eventFilter(watched, event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.begin_resize(event.globalPosition().toPoint()):
            event.accept()
            return

        if event.button() == Qt.LeftButton and self.title_bar.geometry().contains(event.position().toPoint()):
            self.dragging = True
            self.drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self.resizing:
            self.resize_to_global_pos(event.globalPosition().toPoint())
            event.accept()
            return

        if self.dragging and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_position)
            event.accept()

    def mouseReleaseEvent(self, event):
        if self.resizing:
            self.finish_resize()
            event.accept()
            return

        self.dragging = False
        self.save_window_position()
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "app_grid") and not self.control_collapsed:
            self.show_box(self.current_box_index)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.setStyleSheet(POPUP_MENU_STYLE)

        scan_action = QAction("同步桌面和收纳", self)
        scan_action.triggered.connect(lambda checked=False: self.sync_desktop(show_message=True))

        collect_action = QAction("收纳桌面图标", self)
        collect_action.triggered.connect(self.collect_desktop_shortcuts)

        restore_shortcuts_action = QAction("恢复图标到桌面", self)
        restore_shortcuts_action.triggered.connect(self.restore_desktop_shortcuts)

        system_item_action = QAction("添加系统图标", self)
        system_item_action.triggered.connect(self.show_system_item_menu)

        open_config_action = QAction("打开收纳配置文件", self)
        open_config_action.triggered.connect(self.open_config_file)

        reload_action = QAction("重新加载配置", self)
        reload_action.triggered.connect(self.reload_config)

        restart_action = QAction("重启加载新代码", self)
        restart_action.triggered.connect(self.restart_application)

        toggle_containers_action = QAction("显示/隐藏全部收纳盒", self)
        toggle_containers_action.triggered.connect(self.toggle_container_windows)

        autostart_action = QAction("取消开机自启" if self.autostart_enabled() else "开启开机自启", self)
        autostart_action.triggered.connect(self.toggle_autostart)

        save_layout_action = QAction("保存当前布局", self)
        save_layout_action.triggered.connect(lambda checked=False: self.save_layout(show_message=True))

        apply_layout_action = QAction("应用保存布局", self)
        apply_layout_action.triggered.connect(self.apply_saved_layout)

        undo_action = QAction("撤销上一步", self)
        undo_action.triggered.connect(self.undo_last_change)

        menu.addAction(scan_action)
        menu.addAction(collect_action)
        menu.addAction(restore_shortcuts_action)
        menu.addAction(system_item_action)
        menu.addSeparator()
        menu.addAction(toggle_containers_action)
        menu.addAction(autostart_action)
        menu.addAction(save_layout_action)
        menu.addAction(apply_layout_action)
        menu.addAction(undo_action)
        menu.addSeparator()
        menu.addAction(open_config_action)
        menu.addAction(reload_action)
        menu.addAction(restart_action)
        menu.exec(event.globalPos())

    def closeEvent(self, event):
        self.save_window_position()
        if self.pet_window:
            self.pet_window.close()
        event.accept()
