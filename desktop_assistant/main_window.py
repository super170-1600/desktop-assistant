import os
import shutil
import sys
import ctypes
import ctypes.wintypes
import json
from copy import deepcopy
from pathlib import Path

from PySide6.QtCore import QEvent, QFileInfo, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QAction, QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QStyle,
    QSystemTrayIcon,
    QFileIconProvider,
    QVBoxLayout,
    QWidget,
)

from desktop_assistant import box_model
from desktop_assistant.constants import ALL_BOXES_VIEW_INDEX, INBOX_VIEW_INDEX
from desktop_assistant.containers import CategoryContainer
from desktop_assistant.dialogs import (
    BoxManagerDialog,
    FolderBrowserDialog,
    ImportProgressDialog,
    MergeConfirmDialog,
    PopupDialog,
    ShortcutSelectionDialog,
    ask_confirmation,
    ask_text,
    show_info,
    show_warning,
)
from desktop_assistant.geometry import snapped_position, snapped_resize_geometry
from desktop_assistant.storage import (
    APP_ROOT,
    AUTOSTART_RUN_VALUE_NAME,
    AUTOSTART_SHORTCUT_PATH,
    clean_shortcut_name,
    CONFIG_PATH,
    DEFAULT_BOX_ORDER,
    FILE_OPERATION_LOG_PATH,
    LEGACY_AUTOSTART_SHORTCUT_PATH,
    LEGACY_SHORTCUT_STORAGE_DIR,
    RECOVERY_BOX_NAME,
    SHORTCUT_STORAGE_DIR,
    desktop_dirs,
    icon_file_from_url,
    is_inside_folder,
    is_storage_root,
    legacy_storage_items,
    load_config,
    missing_indexed_items,
    migrate_legacy_box_names,
    normalize_config,
    preferred_desktop_dir,
    rewrite_indexed_path_prefix,
    save_config,
    set_save_error_handler,
    shortcut_files,
    storage_dirs,
    storage_items,
    unindexed_storage_items,
    unique_path,
)
from desktop_assistant.services import (
    CodeReloadService,
    ExternalPathImportThread,
    FileOperationJournal,
    FileSyncService,
    FileTransactionService,
    LayoutService,
    ShellFileResult,
    ShellFileService,
    clamped_rect,
    first_free_rect,
    list_folder_entries,
    rect_overlaps,
    screen_rect_for_window_rect,
    search_config_apps,
)
from desktop_assistant.styles import POPUP_MENU_STYLE
from desktop_assistant.widgets import APP_MIME_TYPE, AppButton, DragScrollBar


STARTUP_ARGUMENT = "--startup"
LEGACY_AUTOSTART_RUN_VALUE_NAMES = ("DesktopAssistant",)


class DesktopAssistant(QWidget):
    RESIZE_MARGIN = 8
    MIN_WIDTH = 460
    MIN_HEIGHT = 280
    HOTKEY_ID = 0xDA51
    WM_HOTKEY = 0x0312
    MOD_CONTROL = 0x0002
    MOD_SHIFT = 0x0004
    VK_SPACE = 0x20

    def __init__(self, startup_options=None):
        super().__init__()

        self.startup_options = startup_options or {}
        self.config = load_config()
        self.bind_config_services()
        self.undo_stack = []
        self.current_box_index = self.default_view_index()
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
        self._force_quit = False
        self.is_explicit_exit = False
        self._global_hotkey_registered = False
        self._tray_notice_shown = bool(self.config.get("tray_notification_shown", False))
        self._hidden_container_keys = None
        self.search_result_buttons = []
        self.search_result_index = -1
        self.layout_snapshot_timer = QTimer(self)
        self.layout_snapshot_timer.setSingleShot(True)
        self.layout_snapshot_timer.setInterval(800)
        self.layout_snapshot_timer.timeout.connect(self.save_automatic_layout_snapshot)
        self.file_operation_threads = []
        self.file_operation_dialogs = {}
        self.drag_target_button = None
        self.file_transaction_service = FileTransactionService(FileOperationJournal(FILE_OPERATION_LOG_PATH))
        self.shell_file_service = ShellFileService()
        self.reconciled_file_operations = self.file_transaction_service.reconcile_incomplete()
        self.refresh_autostart_if_enabled()

        self.setWindowTitle("桌面软件收纳盒")
        # The control panel must be a real top-level window. Qt.Tool combined
        # with WA_ShowWithoutActivating can report isVisible() == True on
        # Windows while no usable native window is presented to the user.
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setMinimumSize(self.MIN_WIDTH, self.MIN_HEIGHT)

        self.init_ui()
        self.init_system_tray()
        set_save_error_handler(self.handle_config_save_error)
        self.restore_window_position()
        self.show_box(self.default_view_index())
        self.show_container_windows()
        self.show_box(self.current_box_index)
        self._active_display_environment = self.current_display_environment()
        QTimer.singleShot(1200, self.schedule_automatic_layout_snapshot)

        for screen in QGuiApplication.screens():
            screen.geometryChanged.connect(self.handle_screen_changed)
            screen.availableGeometryChanged.connect(self.handle_screen_changed)
        app = QGuiApplication.instance()
        if app:
            app.screenAdded.connect(self.register_screen)
            app.screenRemoved.connect(lambda *_args: self.handle_screen_changed())

        self.file_sync_service = FileSyncService(self)
        self.code_reload_service = CodeReloadService(self) if self.developer_mode() else None
        self.register_global_hotkey()

    def bind_config_services(self):
        self.layout_service = LayoutService(self.config)

    def default_view_index(self):
        return ALL_BOXES_VIEW_INDEX

    def register_screen(self, screen):
        screen.geometryChanged.connect(self.handle_screen_changed)
        screen.availableGeometryChanged.connect(self.handle_screen_changed)
        self.handle_screen_changed()

    def handle_config_save_error(self, error):
        if getattr(self, "_showing_config_save_error", False):
            return
        self._showing_config_save_error = True
        try:
            show_warning(
                self,
                "配置保存失败",
                "桌面助手无法保存当前设置。为避免误以为操作已经持久化，请检查磁盘空间和文件权限。\n\n"
                f"{error}",
            )
        finally:
            self._showing_config_save_error = False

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

        self.close_button = QPushButton("×")
        self.close_button.setObjectName("closeButton")
        self.close_button.setFixedSize(28, 28)
        self.close_button.setToolTip("隐藏到系统托盘")
        self.close_button.clicked.connect(self.close)

        title_layout.addWidget(self.title_label)
        title_layout.addStretch()
        title_layout.addWidget(self.fold_control_button)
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
        action_layout.setHorizontalSpacing(8)
        action_layout.setVerticalSpacing(5)

        self.desktop_status_label = QLabel()
        self.desktop_status_label.setObjectName("statusLabel")

        self.collect_button = QPushButton("收纳图标")
        self.collect_button.setObjectName("actionButton")
        self.collect_button.setMinimumSize(88, 32)
        self.collect_button.setToolTip("选择桌面图标、文件或文件夹，放进收纳盒")
        self.collect_button.clicked.connect(self.collect_desktop_shortcuts)

        self.add_container_button = QPushButton("添加容器")
        self.add_container_button.setObjectName("actionButton")
        self.add_container_button.setMinimumSize(88, 32)
        self.add_container_button.setToolTip("新建一个收纳分类")
        self.add_container_button.clicked.connect(self.add_container)

        self.undo_button = QPushButton("撤销")
        self.undo_button.setObjectName("actionButton")
        self.undo_button.setMinimumSize(88, 32)
        self.undo_button.clicked.connect(self.undo_last_change)

        self.more_button = QPushButton("更多")
        self.more_button.setObjectName("actionButton")
        self.more_button.setMinimumSize(88, 30)
        self.more_button.setToolTip("恢复中心、布局备份和开机自启")
        self.more_button.clicked.connect(self.show_more_actions_menu)

        action_layout.addWidget(self.desktop_status_label, 0, 0, 1, 4)
        action_layout.addWidget(self.collect_button, 1, 0)
        action_layout.addWidget(self.add_container_button, 1, 1)
        action_layout.addWidget(self.undo_button, 1, 2)
        action_layout.addWidget(self.more_button, 1, 3)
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
        self.app_area.setAcceptDrops(True)
        self.app_area.setVerticalScrollBar(DragScrollBar(Qt.Vertical, self.app_area))
        self.app_area.setHorizontalScrollBar(DragScrollBar(Qt.Horizontal, self.app_area))
        self.app_area.viewport().setAcceptDrops(True)

        self.app_container = QWidget()
        self.app_container.setAcceptDrops(True)
        self.app_grid = QGridLayout()
        self.app_grid.setContentsMargins(4, 4, 4, 4)
        self.app_grid.setHorizontalSpacing(10)
        self.app_grid.setVerticalSpacing(10)
        self.app_container.setLayout(self.app_grid)
        self.app_area.setWidget(self.app_container)

        self.search_input = QLineEdit()
        self.search_input.setObjectName("searchInput")
        self.search_input.setPlaceholderText("搜索全部收纳盒中的名称、路径或类型")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.handle_search_text_changed)
        self.search_input.installEventFilter(self)

        content.addWidget(self.box_panel)
        content.addWidget(self.app_area, 1)

        control_body_layout.addWidget(self.action_panel)
        control_body_layout.addWidget(self.search_input)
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
                background-color: rgba(248, 252, 255, 128);
                border: 1px solid rgba(255, 255, 255, 180);
                border-radius: 16px;
            }

            QLabel#titleLabel {
                color: #162033;
                font-size: 16px;
                font-weight: 700;
            }

            QLabel#statusLabel {
                color: rgba(22, 32, 51, 215);
                font-size: 12px;
            }

            QLabel#actionGroupLabel {
                color: rgba(22, 32, 51, 180);
                font-size: 12px;
                font-weight: 700;
                padding-left: 2px;
            }

            QLabel#sectionTitle {
                color: #ffffff;
                background-color: rgba(52, 122, 210, 138);
                border: 1px solid rgba(150, 205, 255, 170);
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

            QLabel#cardMeta {
                color: #4b5563;
                font-size: 12px;
            }

            QLabel#emptyState {
                color: rgba(22, 32, 51, 210);
                font-size: 14px;
                line-height: 1.45;
                padding: 18px;
            }

            QFrame#actionPanel {
                background-color: rgba(255, 255, 255, 72);
                border: 1px solid rgba(255, 255, 255, 160);
                border-radius: 10px;
            }

            QFrame#boxSection {
                background-color: rgba(249, 252, 255, 252);
                border: 1px solid rgba(96, 165, 250, 130);
                border-radius: 10px;
            }

            QLineEdit#searchInput {
                background-color: white;
                color: #111827;
                border: 1px solid #b9c9df;
                border-radius: 9px;
                padding: 7px 10px;
                font-size: 13px;
            }

            QFrame#boxPanel {
                background-color: rgba(255, 255, 255, 66);
                border: 1px solid rgba(255, 255, 255, 150);
                border-radius: 12px;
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
                background-color: rgba(255, 255, 255, 82);
                color: #162033;
                border: 1px solid rgba(105, 135, 170, 88);
                border-radius: 8px;
                font-size: 13px;
                padding: 7px;
                text-align: center;
            }

            QPushButton:hover {
                background-color: rgba(255, 255, 255, 148);
                border-color: rgba(75, 145, 215, 145);
            }

            QPushButton:pressed {
                background-color: rgba(205, 228, 250, 170);
            }

            QPushButton#boxButton {
                text-align: left;
                font-size: 14px;
                padding-left: 12px;
            }

            QPushButton#activeBoxButton {
                background-color: rgba(72, 145, 220, 150);
                color: white;
                border-color: rgba(72, 145, 220, 185);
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
                background-color: rgba(250, 252, 255, 246);
                color: #111827;
                border: 1px solid rgba(36, 55, 80, 70);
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
                border-color: rgba(57, 150, 230, 180);
            }

            QToolButton#appButton[dragTarget="true"],
            QToolButton#appRowButton[dragTarget="true"] {
                background-color: rgba(226, 242, 255, 255);
                border: 2px solid rgba(49, 133, 255, 225);
            }

            QToolButton#appButton:pressed {
                background-color: rgba(230, 240, 250, 255);
            }

            QToolButton#appRowButton {
                background-color: rgba(250, 252, 255, 246);
                color: #111827;
                border: 1px solid rgba(36, 55, 80, 62);
                border-radius: 8px;
                font-size: 12px;
                padding: 6px 10px;
                text-align: left;
                min-height: 42px;
            }

            QToolButton#appRowButton:hover {
                background-color: rgba(255, 255, 255, 255);
                border-color: rgba(57, 150, 230, 180);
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
                background-color: rgba(220, 235, 250, 170);
                color: #111827;
                border: 1px solid rgba(96, 145, 190, 115);
                border-radius: 8px;
                font-size: 12px;
                padding: 4px 8px;
            }

            QPushButton#cardButton:hover {
                background-color: rgba(205, 228, 250, 225);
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
        self.update_layout_lock_button()
        self.apply_control_collapsed(self.control_collapsed, save=False)

    def init_system_tray(self):
        self.tray_icon = QSystemTrayIcon(self)
        icon = self.windowIcon()
        if icon.isNull():
            icon = QApplication.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
            self.setWindowIcon(icon)
        self.tray_icon.setIcon(icon)
        self.tray_icon.setToolTip("桌面助手 · Ctrl+Shift+Space 唤醒")

        self.tray_menu = QMenu()
        self.tray_show_action = QAction("显示主窗口", self)
        self.tray_show_action.triggered.connect(self.show_and_activate)
        self.tray_hide_action = QAction("隐藏主窗口", self)
        self.tray_hide_action.triggered.connect(self.hide_to_tray)
        self.tray_settings_action = QAction("打开设置", self)
        self.tray_settings_action.triggered.connect(self.open_settings_from_tray)
        recovery_action = QAction("文件恢复中心", self)
        recovery_action.triggered.connect(self.show_recovery_from_tray)
        layout_action = QAction("恢复最近自动布局", self)
        layout_action.triggered.connect(self.restore_layout_from_tray)
        self.tray_quit_action = QAction("退出程序", self)
        self.tray_quit_action.triggered.connect(self.quit_application)

        self.tray_menu.addAction(self.tray_show_action)
        self.tray_menu.addAction(self.tray_hide_action)
        self.tray_menu.addAction(self.tray_settings_action)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction(recovery_action)
        self.tray_menu.addAction(layout_action)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction(self.tray_quit_action)
        self.tray_menu.aboutToShow.connect(self.update_tray_menu)
        self.tray_icon.setContextMenu(self.tray_menu)
        self.tray_icon.activated.connect(self.handle_tray_activation)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon.show()

    def update_tray_menu(self):
        self.tray_show_action.setEnabled(not self.isVisible())
        self.tray_hide_action.setEnabled(self.isVisible())

    def handle_tray_activation(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_and_activate()

    def show_recovery_from_tray(self):
        self.show_and_activate()
        self.show_recovery_center()

    def restore_layout_from_tray(self):
        self.show_and_activate()
        self.apply_latest_automatic_layout()

    def open_settings_from_tray(self):
        self.show_and_activate()
        QTimer.singleShot(0, self.show_more_actions_menu)

    def show_and_activate(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        if self._hidden_container_keys is None:
            self.show_container_windows()
        else:
            for key in self._hidden_container_keys:
                window = self.container_windows.get(key)
                if window:
                    window.show()
            self._hidden_container_keys = None
            self.update_container_button_text()
        # Container windows are independent top-level tool windows. Showing them
        # after raising the control panel can put the panel behind a container,
        # which makes startup look as though the panel failed. Restore all
        # containers first, then make the control panel the final raised window.
        self.setWindowState((self.windowState() & ~Qt.WindowState.WindowMinimized) | Qt.WindowState.WindowActive)
        self.raise_()
        self.activateWindow()
        self.temporarily_raise_window()
        self.search_input.setFocus()

    def temporarily_raise_window(self):
        if sys.platform != "win32":
            return

        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.show()
        self.raise_()
        self.activateWindow()
        QTimer.singleShot(120, self.clear_temporary_raise)

    def clear_temporary_raise(self):
        # Changing a top-level window flag makes Qt hide and recreate the
        # native window. Remember the intended visibility before doing so;
        # checking isVisible() afterwards always returns False and used to
        # leave the control panel permanently hidden after every activation.
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, False)
        if was_visible:
            self.show()
            self.raise_()
            self.activateWindow()

    def start_hidden_to_tray(self):
        self.hide_to_tray()

    def hide_to_tray(self):
        self._hidden_container_keys = [
            key for key, window in self.container_windows.items() if window.isVisible()
        ]
        for window in self.container_windows.values():
            window.hide()
        self.hide()
        self.update_container_button_text()

    def toggle_window_visibility(self):
        if self.isVisible():
            self.hide_to_tray()
        else:
            self.show_and_activate()

    def quit_application(self):
        self._force_quit = True
        self.is_explicit_exit = True
        self.save_window_position()
        self.shutdown_runtime_resources()
        if hasattr(self, "tray_icon") and QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon.hide()
        self.unregister_global_hotkey()
        for window in list(self.container_windows.values()):
            window.close()
        self.close()
        app = QApplication.instance()
        if app:
            app.quit()

    def shutdown_runtime_resources(self):
        set_save_error_handler(None)
        if hasattr(self, "layout_snapshot_timer") and self.layout_snapshot_timer.isActive():
            self.layout_snapshot_timer.stop()
        for service in (self.file_sync_service, self.code_reload_service):
            if service is None:
                continue
            timer = getattr(service, "timer", None)
            if timer is not None:
                timer.stop()
            watcher = getattr(service, "watcher", None)
            if watcher is not None:
                watched_paths = []
                if hasattr(watcher, "files"):
                    watched_paths.extend(watcher.files())
                if hasattr(watcher, "directories"):
                    watched_paths.extend(watcher.directories())
                if watched_paths:
                    watcher.removePaths(watched_paths)
        app = QApplication.instance()
        server = getattr(app, "_desktop_assistant_activation_server", None) if app else None
        if server is not None:
            server.close()
            app._desktop_assistant_activation_server = None

    def register_global_hotkey(self):
        if sys.platform != "win32" or self._global_hotkey_registered:
            return False
        try:
            self._global_hotkey_registered = bool(
                ctypes.windll.user32.RegisterHotKey(
                    int(self.winId()),
                    self.HOTKEY_ID,
                    self.MOD_CONTROL | self.MOD_SHIFT,
                    self.VK_SPACE,
                )
            )
        except (AttributeError, OSError):
            self._global_hotkey_registered = False
        return self._global_hotkey_registered

    def unregister_global_hotkey(self):
        if sys.platform != "win32" or not self._global_hotkey_registered:
            return
        try:
            ctypes.windll.user32.UnregisterHotKey(int(self.winId()), self.HOTKEY_ID)
        except (AttributeError, OSError):
            pass
        self._global_hotkey_registered = False

    def nativeEvent(self, event_type, message):
        if sys.platform == "win32":
            try:
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message == self.WM_HOTKEY and msg.wParam == self.HOTKEY_ID:
                    self.toggle_window_visibility()
                    return True, 0
            except (AttributeError, TypeError, ValueError):
                pass
        return super().nativeEvent(event_type, message)

    def update_desktop_status(self):
        desktop_count = sum(
            1
            for folder in desktop_dirs()
            for path in shortcut_files(folder, include_all=True)
            if not is_storage_root(path)
        )
        stored_count = len(storage_items())
        self.desktop_status_label.setText(f"桌面 {desktop_count} 个 · 已收纳 {stored_count} 个")

    def show_status_message(self, message, duration_ms=2800):
        if not hasattr(self, "desktop_status_label"):
            return

        self.desktop_status_label.setText(message)
        QTimer.singleShot(duration_ms, self.update_desktop_status)

    def layout_locked(self):
        return bool(self.config.get("layout_locked", False))

    def update_layout_lock_button(self):
        if not hasattr(self, "layout_lock_button"):
            return

        if self.layout_locked():
            self.layout_lock_button.setText("解锁布局")
            self.layout_lock_button.setToolTip("解锁后可以移动、缩放、合并收纳盒")
        else:
            self.layout_lock_button.setText("锁定布局")
            self.layout_lock_button.setToolTip("锁定后防止误拖、误缩放、误合并")

    def toggle_layout_lock(self):
        locked = not self.layout_locked()
        self.config["layout_locked"] = locked
        save_config(self.config)
        self.update_layout_lock_button()
        self.refresh_container_windows()
        self.show_status_message("布局已锁定，收纳盒不会被误移动。" if locked else "布局已解锁，可以继续调整收纳盒。")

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

    def developer_mode(self):
        return not getattr(sys, "frozen", False) and bool(self.config.get("developer_mode", False))

    def show_more_actions_menu(self):
        menu = QMenu(self)
        menu.setStyleSheet(POPUP_MENU_STYLE)

        sync_action = QAction("同步桌面与仓库", self)
        sync_action.triggered.connect(lambda checked=False: self.sync_desktop(show_message=True))
        restore_action = QAction("恢复项目到桌面", self)
        restore_action.triggered.connect(self.restore_desktop_shortcuts)
        containers_action = QAction(
            "隐藏全部收纳盒" if self.any_container_visible() else "显示全部收纳盒",
            self,
        )
        containers_action.triggered.connect(self.toggle_container_windows)
        lock_action = QAction("解锁布局" if self.layout_locked() else "锁定布局", self)
        lock_action.triggered.connect(self.toggle_layout_lock)
        save_layout_action = QAction("保存当前布局", self)
        save_layout_action.triggered.connect(lambda checked=False: self.save_layout(show_message=True))
        apply_layout_action = QAction("应用布局预设", self)
        apply_layout_action.triggered.connect(self.apply_saved_layout)
        autostart_action = QAction("取消开机自启" if self.autostart_enabled() else "开启开机自启", self)
        autostart_action.triggered.connect(self.toggle_autostart)

        recovery_action = QAction("文件恢复中心", self)
        recovery_action.triggered.connect(self.show_recovery_center)
        export_action = QAction("导出配置与布局", self)
        export_action.triggered.connect(self.export_config_bundle)
        import_action = QAction("导入配置与布局", self)
        import_action.triggered.connect(self.import_config_bundle)

        if self.current_box_index >= 0:
            self.add_sort_actions(menu, self.current_box_index)
        menu.addAction(sync_action)
        menu.addAction(restore_action)
        menu.addAction(recovery_action)
        menu.addSeparator()
        menu.addAction(containers_action)
        menu.addAction(lock_action)
        menu.addAction(save_layout_action)
        menu.addAction(apply_layout_action)
        if self.layout_service.recovery_choices():
            recovery_layout_action = QAction("恢复最近自动布局", self)
            recovery_layout_action.triggered.connect(self.apply_latest_automatic_layout)
            menu.addAction(recovery_layout_action)
        menu.addSeparator()
        menu.addAction(export_action)
        menu.addAction(import_action)
        menu.addSeparator()
        menu.addAction(autostart_action)
        menu.exec(self.more_button.mapToGlobal(self.more_button.rect().bottomLeft()))

    def remember_state(self, label, file_operations=None):
        self.undo_stack.append(
            {
                "label": label,
                "config": deepcopy(self.config),
                "current_box_index": self.current_box_index,
                "file_operations": list(file_operations or []),
            }
        )
        self.undo_stack = self.undo_stack[-20:]

    def attach_file_operations_to_last_undo(self, operations):
        if self.undo_stack and operations:
            self.undo_stack[-1]["file_operations"] = list(operations)

    def undo_last_change(self):
        if not self.undo_stack:
            show_info(self, "撤销", "没有可以撤销的操作。")
            return

        snapshot = self.undo_stack[-1]
        try:
            for operation in reversed(snapshot.get("file_operations", [])):
                self.file_transaction_service.validate_undo(operation)
            for operation in reversed(snapshot.get("file_operations", [])):
                self.file_transaction_service.undo(operation)
        except Exception as error:
            show_warning(self, "撤销失败", f"文件状态已发生变化，为避免覆盖数据，本次撤销已停止。\n\n{error}")
            return

        self.undo_stack.pop()
        self.config = deepcopy(snapshot["config"])
        self.bind_config_services()
        self.current_box_index = snapshot.get("current_box_index", self.current_box_index)
        save_config(self.config)
        if self.current_box_index >= 0:
            self.current_box_index = min(self.current_box_index, len(self.config.get("boxes", [])) - 1)
        self.update_layout_lock_button()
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

    def quote_command_part(self, value):
        return f'"{str(value).replace(chr(34), chr(34) + chr(34))}"'

    def packaged_executable_path(self):
        if getattr(sys, "frozen", False):
            return Path(sys.executable).resolve()
        return APP_ROOT.resolve() / "dist" / "DesktopAssistant" / "DesktopAssistant.exe"

    def autostart_uses_packaged_executable(self):
        return getattr(sys, "frozen", False) or self.packaged_executable_path().exists()

    def autostart_command(self):
        if self.autostart_uses_packaged_executable():
            return f"{self.quote_command_part(self.packaged_executable_path())} {STARTUP_ARGUMENT}"
        script_path = APP_ROOT.resolve() / "desktop-assistant.py"
        return (
            f"{self.quote_command_part(self.autostart_python_path().resolve())} "
            f"{self.quote_command_part(script_path)} {STARTUP_ARGUMENT}"
        )

    def autostart_expected_paths(self):
        if getattr(sys, "frozen", False):
            return [str(Path(sys.executable).resolve()).casefold()]
        paths = [str((APP_ROOT.resolve() / "desktop-assistant.py")).casefold()]
        packaged = self.packaged_executable_path()
        if packaged.exists():
            paths.append(str(packaged).casefold())
        return paths

    def autostart_command_belongs_to_app(self, value):
        command = str(value).casefold()
        return any(path in command for path in self.autostart_expected_paths())

    def autostart_command_is_current(self, value):
        return str(value).strip().casefold() == self.autostart_command().strip().casefold()

    def autostart_run_value_names(self):
        return (AUTOSTART_RUN_VALUE_NAME, *LEGACY_AUTOSTART_RUN_VALUE_NAMES)

    def autostart_run_key_value(self, value_name=AUTOSTART_RUN_VALUE_NAME):
        if os.name != "nt":
            return None

        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_READ,
            ) as key:
                value, _value_type = winreg.QueryValueEx(key, value_name)
                return value
        except OSError:
            return None

    def autostart_run_key_enabled(self):
        if os.name != "nt":
            return False

        return any(
            value and self.autostart_command_belongs_to_app(value)
            for value in (self.autostart_run_key_value(name) for name in self.autostart_run_value_names())
        )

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
        if os.name == "nt":
            try:
                value = self.autostart_run_key_value()
                if not value or not self.autostart_command_is_current(value):
                    self.write_autostart_run_key()
                self.remove_legacy_autostart_run_keys()
                self.remove_autostart_fallback_files()
                return
            except OSError:
                pass

        self.write_autostart_fallback_launcher()

    def write_autostart_run_key(self):
        if os.name != "nt":
            raise OSError("当前平台不支持 Windows 注册表自启动")

        import winreg

        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.SetValueEx(key, AUTOSTART_RUN_VALUE_NAME, 0, winreg.REG_SZ, self.autostart_command())

    def write_autostart_fallback_launcher(self):
        app_dir = APP_ROOT.resolve()

        if self.autostart_uses_packaged_executable():
            executable = self.packaged_executable_path()
            launcher = f'@echo off\r\ncd /d "{executable.parent}"\r\nstart "" "{executable}" {STARTUP_ARGUMENT}\r\n'
        else:
            script_path = app_dir / "desktop-assistant.py"
            if not script_path.exists():
                raise OSError(f"启动脚本不存在：{script_path}")

            python_path = self.autostart_python_path().resolve()
            launcher = f'@echo off\r\ncd /d "{app_dir}"\r\nstart "" "{python_path}" "{script_path}" {STARTUP_ARGUMENT}\r\n'

        AUTOSTART_SHORTCUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        AUTOSTART_SHORTCUT_PATH.write_text(launcher, encoding="ascii")
        if LEGACY_AUTOSTART_SHORTCUT_PATH.exists():
            LEGACY_AUTOSTART_SHORTCUT_PATH.unlink()

    def remove_autostart_fallback_files(self):
        for path in (AUTOSTART_SHORTCUT_PATH, LEGACY_AUTOSTART_SHORTCUT_PATH):
            if path.exists():
                path.unlink()

    def remove_legacy_autostart_run_keys(self):
        if os.name != "nt":
            return

        import winreg

        for value_name in LEGACY_AUTOSTART_RUN_VALUE_NAMES:
            value = self.autostart_run_key_value(value_name)
            if not value or not self.autostart_command_belongs_to_app(value):
                continue
            try:
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Run",
                    0,
                    winreg.KEY_SET_VALUE,
                ) as key:
                    winreg.DeleteValue(key, value_name)
            except OSError:
                pass

    def remove_autostart_launcher(self):
        self.remove_autostart_fallback_files()

        if os.name == "nt":
            import winreg

            for value_name in self.autostart_run_value_names():
                value = self.autostart_run_key_value(value_name)
                if value_name != AUTOSTART_RUN_VALUE_NAME and not self.autostart_command_belongs_to_app(value or ""):
                    continue
                try:
                    with winreg.OpenKey(
                        winreg.HKEY_CURRENT_USER,
                        r"Software\Microsoft\Windows\CurrentVersion\Run",
                        0,
                        winreg.KEY_SET_VALUE,
                    ) as key:
                        winreg.DeleteValue(key, value_name)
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

        self.config["silent_start_on_autostart"] = True
        save_config(self.config)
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

        self.repair_container_layout(save=False)
        self.update_container_button_text()

    def available_screen_rects(self):
        rects = [screen.availableGeometry() for screen in QGuiApplication.screens()]
        if rects:
            return rects

        screen = QGuiApplication.primaryScreen()
        return [screen.availableGeometry()] if screen else []

    def current_display_environment(self):
        environment = []
        for screen in QGuiApplication.screens():
            geometry = screen.geometry()
            available = screen.availableGeometry()
            environment.append(
                {
                    "x": geometry.x(),
                    "y": geometry.y(),
                    "width": available.width(),
                    "height": available.height(),
                    "scale": round(float(screen.devicePixelRatio()), 2),
                }
            )
        return sorted(environment, key=lambda item: (item["x"], item["y"], item["width"], item["height"]))

    def screen_rect_for_window(self, window, screen_rects):
        primary = QGuiApplication.primaryScreen()
        primary_rect = primary.availableGeometry() if primary else None
        return screen_rect_for_window_rect(window.frameGeometry(), screen_rects, primary_rect)

    def clamped_container_rect(self, window, screen_rect):
        return clamped_rect(
            window.geometry(),
            screen_rect,
            window.MIN_WIDTH,
            window.minimum_resize_height(),
        )

    def container_rect_overlaps(self, rect, placed_rects):
        return rect_overlaps(rect, placed_rects)

    def first_free_container_rect(self, window, screen_rect, placed_rects):
        return first_free_rect(
            window.geometry(),
            screen_rect,
            placed_rects,
            window.MIN_WIDTH,
            window.minimum_resize_height(),
        )

    def repair_container_layout(self, save=True):
        visible_windows = [window for window in self.container_windows.values() if window.isVisible()]
        if not visible_windows:
            return False

        screen_rects = self.available_screen_rects()
        placed_rects = []
        changed = False

        for window in sorted(visible_windows, key=lambda item: item.container_key):
            screen_rect = self.screen_rect_for_window(window, screen_rects)
            target_rect = self.clamped_container_rect(window, screen_rect)
            if self.container_rect_overlaps(target_rect, placed_rects):
                target_rect = self.first_free_container_rect(window, screen_rect, placed_rects)

            if target_rect != window.geometry():
                window.setGeometry(target_rect)
                changed = True
            placed_rects.append(target_rect)

        if changed and save:
            for window in visible_windows:
                window.save_geometry()

        return changed

    def restore_container_layout_for_current_screen(self, save=True):
        visible_windows = [window for window in self.container_windows.values() if window.isVisible()]
        if not visible_windows:
            return False

        for window in visible_windows:
            window.restore_geometry()

        return self.repair_container_layout(save=save)

    def finish_screen_layout_update(self):
        environment = self.current_display_environment()
        matched = self.layout_service.best_recovery_for_environment(environment)
        if matched and getattr(self, "_active_display_environment", None) != environment:
            self.apply_layout_snapshot(matched, show_message=False)
            self.show_status_message("已匹配当前显示器环境并恢复对应布局。")
        changed = self.restore_container_layout_for_current_screen(save=True)
        if changed:
            self.show_status_message("检测到屏幕变化，已按当前分辨率恢复布局。")
        self.schedule_automatic_layout_snapshot()
        self._active_display_environment = environment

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

        layout_name = ""
        if show_message:
            layout_name, accepted = ask_text(self, "保存布局", "给这个布局起个名字：")
            if not accepted:
                return
            layout_name = layout_name.strip()

        snapshot = self.current_layout_snapshot(layout_name)
        self.layout_service.save_snapshot(snapshot, add_to_history=show_message)
        save_config(self.config)
        if show_message:
            show_info(self, "保存布局", f"已保存“{snapshot['name']}”：容器组合、位置和大小都已记录。")

    def schedule_automatic_layout_snapshot(self):
        self.layout_snapshot_timer.start()

    def save_automatic_layout_snapshot(self):
        snapshot = self.current_layout_snapshot("自动备份")
        if self.layout_service.save_recovery_snapshot(snapshot):
            save_config(self.config)

    def apply_latest_automatic_layout(self):
        snapshots = self.layout_service.recovery_choices()
        if not snapshots:
            show_info(self, "恢复布局", "还没有自动布局备份。")
            return
        self.apply_layout_snapshot(snapshots[0])

    def current_layout_snapshot(self, layout_name=""):
        return self.layout_service.create_snapshot(
            layout_name,
            self.layout_locked(),
            self.current_display_environment(),
        )

    def saved_layout_choices(self):
        return self.layout_service.saved_choices()

    def trim_saved_layouts(self, limit=20):
        self.layout_service.trim_history(limit)

    def apply_saved_layout(self):
        layouts = self.saved_layout_choices()
        recovery_layouts = self.layout_service.recovery_choices()
        if not layouts and not recovery_layouts:
            show_info(self, "应用布局", "还没有保存过布局。")
            return

        menu = QMenu(self)
        menu.setStyleSheet(POPUP_MENU_STYLE)
        if layouts:
            manual_title = menu.addAction("手动布局预设")
            manual_title.setEnabled(False)
            for index, layout in enumerate(layouts):
                name = layout.get("name", "未命名布局")
                created_at = layout.get("created_at", "")
                title = f"{name}  ·  {created_at}" if created_at else name
                action = QAction(title, self)
                action.setData(index)
                action.triggered.connect(lambda checked=False, i=index: self.apply_layout_snapshot(layouts[i]))
                menu.addAction(action)

        if recovery_layouts:
            if layouts:
                menu.addSeparator()
            recovery_title = menu.addAction("自动布局备份（最近 5 份）")
            recovery_title.setEnabled(False)
            for index, layout in enumerate(recovery_layouts):
                created_at = layout.get("created_at", "")
                title = f"自动备份  ·  {created_at}" if created_at else "自动备份"
                action = QAction(title, self)
                action.triggered.connect(
                    lambda checked=False, i=index: self.apply_layout_snapshot(recovery_layouts[i])
                )
                menu.addAction(action)

        menu.installEventFilter(self)
        self.saved_layout_menu = menu
        self.saved_layout_menu_layouts = layouts
        anchor = self.apply_layout_button if hasattr(self, "apply_layout_button") else self
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))
        self.saved_layout_menu = None
        self.saved_layout_menu_layouts = None

    def delete_saved_layout(self, layout):
        name = layout.get("name", "未命名布局")
        if not ask_confirmation(self, "删除布局", f"确定要删除“{name}”吗？"):
            return

        self.layout_service.delete_snapshot(layout)
        save_config(self.config)
        show_info(self, "删除布局", f"已删除“{name}”。")

    def apply_layout_snapshot(self, saved_layout, show_message=True):
        self.remember_state("应用保存布局")
        self.layout_service.apply_snapshot(saved_layout)

        save_config(self.config)
        if self.current_box_index >= 0:
            self.current_box_index = min(self.current_box_index, len(self.config.get("boxes", [])) - 1)
        self.control_collapsed = bool(self.config.get("control_panel", {}).get("collapsed", False))
        self.apply_control_collapsed(self.control_collapsed, save=False)
        self.update_layout_lock_button()
        self.restore_window_position()
        self.update_desktop_status()
        self.rebuild_box_buttons()
        self.rebuild_container_windows()
        self.show_box(self.current_box_index)
        self.refresh_file_sync_watches()
        if show_message:
            show_info(self, "应用布局", f"已应用“{saved_layout.get('name', '保存的布局')}”。")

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

    def shift_container_settings_after_removed(self, removed_identity):
        self.layout_service.remove_container_identity(removed_identity)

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
        box_identity = box_model.box_identity(self.config, box_index)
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
            self.shift_container_settings_after_removed(box_identity)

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

    def rename_box_references(self, target, old_name, new_name):
        if not isinstance(target, dict):
            return

        for box in target.get("boxes", []):
            if box.get("name") == old_name:
                box["name"] = new_name


    def update_renamed_default_box_marker(self, target, old_name, new_name):
        if not isinstance(target, dict):
            return

        removed_defaults = target.setdefault("removed_default_boxes", [])
        if old_name in DEFAULT_BOX_ORDER and new_name not in DEFAULT_BOX_ORDER and old_name not in removed_defaults:
            removed_defaults.append(old_name)
        if new_name in removed_defaults:
            target["removed_default_boxes"] = [
                name for name in removed_defaults if name != new_name
            ]

    def rename_box(self, box_index):
        boxes = self.config.get("boxes", [])
        if not 0 <= box_index < len(boxes):
            return

        old_name = boxes[box_index].get("name", "未命名")
        new_name, accepted = ask_text(self, "重命名收纳盒", f"当前名称：{old_name}\n请输入新名称：")
        if not accepted:
            return

        new_name = new_name.strip()
        if not new_name or new_name == old_name:
            return

        if any(index != box_index and box.get("name") == new_name for index, box in enumerate(boxes)):
            show_warning(self, "重命名收纳盒", f"已经有一个收纳盒叫“{new_name}”。")
            return

        self.remember_state(f"重命名收纳盒“{old_name}”")
        boxes[box_index]["name"] = new_name

        self.rename_box_references(self.config, old_name, new_name)
        self.update_renamed_default_box_marker(self.config, old_name, new_name)
        for layout in self.config.get("saved_layouts", []):
            self.rename_box_references(layout, old_name, new_name)
        if isinstance(self.config.get("saved_layout"), dict):
            self.rename_box_references(self.config["saved_layout"], old_name, new_name)

        save_config(self.config)
        self.current_box_index = box_index
        self.rebuild_container_windows()
        self.rebuild_box_buttons()
        self.show_box(self.current_box_index)
        self.show_status_message(f"已重命名为“{new_name}”。")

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
        inbox_items = self.desktop_inbox_items()
        inbox_button = QPushButton(f"待整理  {len(inbox_items)}")
        inbox_button.setFixedHeight(42)
        inbox_button.setObjectName(
            "activeBoxButton" if self.current_box_index == INBOX_VIEW_INDEX else "boxButton"
        )
        inbox_button.clicked.connect(lambda checked=False: self.select_view(INBOX_VIEW_INDEX))
        self.box_list.insertWidget(0, inbox_button)

        overview_button = QPushButton(f"全部容器  {total_count}")
        overview_button.setFixedHeight(42)
        overview_button.setObjectName("activeBoxButton" if self.current_box_index == ALL_BOXES_VIEW_INDEX else "boxButton")
        overview_button.clicked.connect(lambda checked=False: self.select_view(ALL_BOXES_VIEW_INDEX))
        self.box_list.insertWidget(1, overview_button)

    def desktop_inbox_items(self):
        items = []
        seen = set()
        for folder in desktop_dirs():
            for path in shortcut_files(folder, include_all=True):
                if is_storage_root(path):
                    continue
                key = str(path).casefold()
                if key not in seen:
                    seen.add(key)
                    items.append(path)
        return sorted(items, key=lambda path: path.name.casefold())

    def select_view(self, index):
        if hasattr(self, "search_input") and self.search_input.text():
            self.search_input.blockSignals(True)
            self.search_input.clear()
            self.search_input.blockSignals(False)
        self.show_box(index)

    def app_grid_columns(self, item_width, minimum=1, maximum=4):
        available_width = max(1, self.app_area.viewport().width() - 18)
        return max(minimum, min(maximum, available_width // item_width))

    def set_drag_target_button(self, button):
        if self.drag_target_button is button:
            return

        if self.drag_target_button:
            self.drag_target_button.set_drag_target(False)
        self.drag_target_button = button
        if self.drag_target_button:
            self.drag_target_button.set_drag_target(True)

    def clear_drag_target_button(self):
        self.set_drag_target_button(None)

    def current_app_drop_widgets(self):
        return (self.app_container, self.app_area.viewport())

    def accepts_app_drop(self, watched, event):
        if self.current_box_index < 0:
            return False
        if not event.mimeData().hasFormat(APP_MIME_TYPE):
            return False
        if watched in self.current_app_drop_widgets():
            return True
        return isinstance(watched, AppButton) and watched.box_index == self.current_box_index

    def app_drop_position(self, event, watched):
        position = event.position().toPoint()
        if watched is self.app_container:
            return position
        if isinstance(watched, QWidget):
            return watched.mapTo(self.app_container, position)
        return position

    def app_drop_target_index(self, event, watched):
        position = self.app_drop_position(event, watched)
        buttons = []
        for index in range(self.app_grid.count()):
            widget = self.app_grid.itemAt(index).widget()
            if isinstance(widget, AppButton) and widget.box_index == self.current_box_index:
                buttons.append(widget)

        buttons.sort(key=lambda button: button.app_index)
        for button in buttons:
            rect = button.geometry()
            if position.y() < rect.top():
                return button.app_index
            if rect.top() <= position.y() <= rect.bottom() and position.x() < rect.center().x():
                return button.app_index

        return len(buttons)

    def handle_app_drop(self, event, watched):
        if not self.accepts_app_drop(watched, event):
            return False

        self.clear_drag_target_button()
        data = bytes(event.mimeData().data(APP_MIME_TYPE)).decode("utf-8")
        try:
            source_box, source_app = [int(part) for part in data.split(":", 1)]
        except ValueError:
            return False

        target_app = self.app_drop_target_index(event, watched) if source_box == self.current_box_index else None
        self.move_app(source_box, source_app, self.current_box_index, target_app)
        event.acceptProposedAction()
        return True

    def show_box(self, index):
        boxes = self.config.get("boxes", [])
        self.clear_drag_target_button()

        if index == INBOX_VIEW_INDEX:
            self.current_box_index = INBOX_VIEW_INDEX
            self.clear_app_grid()
            self.rebuild_box_buttons()
            self.show_inbox()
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
            empty = QLabel("这个收纳盒还是空的\n拖入文件，或点击“收纳图标”把桌面项目放进来。")
            empty.setObjectName("emptyState")
            empty.setAlignment(Qt.AlignCenter)
            empty.setWordWrap(True)
            self.app_grid.addWidget(empty, 0, 0)
            return

        view_mode = self.box_view_mode(self.current_box_index)
        columns = 1 if view_mode == "list" else self.app_grid_columns(132, 1, 5)
        for display_index, group in enumerate(box_model.app_display_groups(apps)):
            index = group["app_index"]
            app = group["app"]
            name = app.get("name", "未命名")
            path = app.get("path", "")
            button = self.create_app_button(name, path, self.current_box_index, index, view_mode)
            button.setAcceptDrops(True)
            button.installEventFilter(self)
            if view_mode == "list":
                self.app_grid.addWidget(button, display_index, 0)
            else:
                self.app_grid.addWidget(button, display_index // columns, display_index % columns)

    def show_inbox(self):
        items = self.desktop_inbox_items()
        columns = self.app_grid_columns(180, 1, 4)

        title = QLabel(f"待整理 · 桌面现有 {len(items)} 个项目")
        title.setObjectName("sectionTitle")
        self.app_grid.addWidget(title, 0, 0, 1, max(1, columns - 1))

        collect_button = QPushButton("批量收纳")
        collect_button.setObjectName("cardButton")
        collect_button.clicked.connect(self.collect_desktop_shortcuts)
        self.app_grid.addWidget(collect_button, 0, max(0, columns - 1))

        if not items:
            empty = QLabel("桌面已经整理好了。")
            empty.setObjectName("emptyState")
            empty.setAlignment(Qt.AlignCenter)
            self.app_grid.addWidget(empty, 1, 0, 1, columns)
            return

        for index, path in enumerate(items):
            button = QPushButton(path.name)
            button.setObjectName("cardButton")
            button.setToolTip(str(path))
            button.setIcon(self.icon_provider.icon(QFileInfo(str(path))))
            button.clicked.connect(lambda checked=False, target=path: self.open_target(target))
            self.app_grid.addWidget(button, 1 + index // columns, index % columns)

    def show_all_boxes(self):
        boxes = self.config.get("boxes", [])
        row = 0
        manager_title = QLabel("收纳盒管理")
        manager_title.setObjectName("sectionTitle")
        columns = self.app_grid_columns(280, 1, 5)
        self.app_grid.addWidget(manager_title, row, 0, 1, columns)
        row += 1

        if not boxes:
            empty = QLabel("还没有收纳盒\n点击“添加容器”创建第一个分类。")
            empty.setObjectName("emptyState")
            empty.setAlignment(Qt.AlignCenter)
            empty.setWordWrap(True)
            self.app_grid.addWidget(empty, row, 0, 1, columns)
            return

        card_index = 0
        for box_index, box in enumerate(boxes):
            card = self.create_box_manager_card(box_index, box)
            self.app_grid.addWidget(card, row + card_index // columns, card_index % columns)
            card_index += 1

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
        apps_button = QPushButton("软件")
        apps_button.setObjectName("cardButton")
        apps_button.clicked.connect(lambda checked=False, i=box_index: self.show_box(i))

        for button in (show_button, hide_button, apps_button):
            button_row.addWidget(button)
        button_row.addStretch()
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

    def add_sort_actions(self, menu, box_index, title="排序当前收纳盒"):
        boxes = self.config.get("boxes", [])
        sort_menu = menu.addMenu(title)
        if not 0 <= box_index < len(boxes) or len(boxes[box_index].get("apps", [])) < 2:
            sort_menu.setEnabled(False)
            return sort_menu

        options = (
            ("名称 A-Z", "name", False),
            ("名称 Z-A", "name", True),
            ("类型 A-Z", "type", False),
            ("修改时间 新到旧", "modified", True),
            ("修改时间 旧到新", "modified", False),
        )
        for label, sort_key, reverse in options:
            action = QAction(label, self)
            action.triggered.connect(
                lambda checked=False, b=box_index, key=sort_key, desc=reverse: self.sort_box_apps(b, key, desc)
            )
            sort_menu.addAction(action)
        return sort_menu

    def sort_box_apps(self, box_index, sort_key, reverse=False):
        boxes = self.config.get("boxes", [])
        if not 0 <= box_index < len(boxes):
            return

        box_name = boxes[box_index].get("name", "未命名")
        self.remember_state(f"排序收纳盒“{box_name}”")
        if not box_model.sort_apps(self.config, box_index, sort_key, reverse):
            self.undo_stack.pop()
            return

        save_config(self.config)
        self.desktop_status_label.setText(f"已排序：{box_name}")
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
            self.activate_app_item,
        )
        button.setObjectName("appRowButton" if view_mode == "list" else "appButton")
        button.setToolTip(path)
        button.setIcon(self.icon_for_shortcut(path))
        button.clicked.connect(lambda checked=False, target=path: self.open_target(target))
        return button

    def app_detail_text(self, path):
        if not path:
            return ""

        target = Path(path)
        if target.exists():
            if target.is_dir():
                return f"文件夹 · {target}"
            suffix = target.suffix.upper().lstrip(".") or "文件"
            return f"{suffix} · {target.parent}"
        return str(path)

    def icon_for_shortcut(self, path):
        shortcut_path = Path(path)
        if shortcut_path.suffix.casefold() == ".url":
            icon_path = icon_file_from_url(shortcut_path)
            if icon_path and Path(icon_path).exists():
                return QIcon(icon_path)

        return self.icon_provider.icon(QFileInfo(path))

    def move_app(self, source_box_index, source_app_index, target_box_index, target_app_index=None):
        label = "调整项目顺序" if source_box_index == target_box_index else "移动项目"
        self.remember_state(label)
        if not box_model.move_app(self.config, source_box_index, source_app_index, target_box_index, target_app_index):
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
        target = Path(os.path.expandvars(os.path.expanduser(path))) if path and not path.casefold().startswith("shell:") else None
        exists = bool(target and target.exists())
        menu = QMenu(self)
        menu.setStyleSheet(POPUP_MENU_STYLE)

        open_action = QAction("打开", self)
        open_action.setEnabled(exists or (path and path.casefold().startswith("shell:")))
        open_action.triggered.connect(lambda checked=False, target=path: self.open_target(target))
        menu.addAction(open_action)

        reveal_action = QAction("在资源管理器中显示", self)
        reveal_action.setEnabled(self.can_reveal_path(path))
        reveal_action.triggered.connect(lambda checked=False, target=path: self.open_containing_folder(target))
        menu.addAction(reveal_action)

        menu.addSeparator()

        rename_action = QAction("重命名", self)
        rename_action.setEnabled(exists)
        rename_action.triggered.connect(lambda checked=False, b=box_index, a=app_index: self.rename_app_item(b, a))
        menu.addAction(rename_action)

        remove_action = QAction("从收纳盒移除", self)
        remove_action.triggered.connect(lambda checked=False, b=box_index, a=app_index: self.move_app_out_of_box(b, a))
        menu.addAction(remove_action)

        recycle_action = QAction("删除到回收站", self)
        recycle_action.setEnabled(exists)
        recycle_action.triggered.connect(lambda checked=False, b=box_index, a=app_index: self.recycle_app_item(b, a))
        menu.addAction(recycle_action)

        menu.exec(global_pos)

    def manage_box(self, box_index):
        if not 0 <= box_index < len(self.config.get("boxes", [])):
            return
        BoxManagerDialog(self, box_index, self).exec()

    def can_reveal_path(self, path):
        if not path or str(path).casefold().startswith("shell:"):
            return False
        return Path(path).exists()

    def open_containing_folder(self, path):
        result = self.shell_file_service.reveal_in_explorer(Path(path))
        self.show_shell_result(result, "定位失败")

    def remove_app_from_box(self, box_index, app_index):
        self.remove_app_index_from_config(box_index, app_index, "从收纳盒移除项目", "remove_reference")

    def activate_app_item(self, box_index, app_index):
        app = self.app_at(box_index, app_index)
        if app:
            self.open_target(app.get("path", ""))

    def app_at(self, box_index, app_index):
        boxes = self.config.get("boxes", [])
        if not 0 <= box_index < len(boxes):
            return None
        apps = boxes[box_index].get("apps", [])
        if not 0 <= app_index < len(apps):
            return None
        return apps[app_index]

    def app_operation_context(self, box_index, app_index, app=None):
        boxes = self.config.get("boxes", [])
        box = boxes[box_index] if 0 <= box_index < len(boxes) else {}
        app = app or self.app_at(box_index, app_index) or {}
        return str(box.get("id", "")), str(app.get("id", "") or app.get("path", ""))

    def is_managed_app_path(self, path):
        if not path or str(path).casefold().startswith("shell:"):
            return False
        return any(is_inside_folder(Path(path), folder) for folder in storage_dirs(include_missing=True))

    def record_shell_operation(self, result, box_index=-1, app_index=-1, app=None):
        box_id, item_id = self.app_operation_context(box_index, app_index, app) if box_index >= 0 else ("", "")
        journal = getattr(self.file_transaction_service, "journal", None)
        if journal:
            journal.append(self.shell_file_service.journal_entry(result, box_id=box_id, item_id=item_id))

    def show_shell_result(self, result, title="操作失败"):
        if result.ok:
            return True
        show_warning(self, title, result.error_message or "操作失败。")
        return False

    def refresh_after_file_action(self):
        self.update_desktop_status()
        self.show_box(self.current_box_index)
        self.refresh_container_windows()
        self.refresh_file_sync_watches()

    def remove_app_index_from_config(self, box_index, app_index, label, operation_type):
        app = self.app_at(box_index, app_index)
        if not app:
            return False

        self.remember_state(label)
        if not box_model.remove_app(self.config, box_index, app_index):
            self.undo_stack.pop()
            return False

        if not save_config(self.config):
            snapshot = self.undo_stack.pop()
            self.config = snapshot["config"]
            show_warning(self, "保存失败", "配置保存失败，项目仍保留在收纳盒中。")
            self.refresh_after_file_action()
            return False

        shell_result = ShellFileResult(
            True,
            operation_type,
            source_path=str(app.get("path", "")),
        )
        self.record_shell_operation(shell_result, box_index, app_index, app)
        self.refresh_after_file_action()
        return True

    def rename_app_item(self, box_index, app_index):
        app = self.app_at(box_index, app_index)
        if not app:
            return

        source = Path(app.get("path", ""))
        new_name, accepted = ask_text(
            self,
            "重命名",
            "请输入新的完整文件名。修改扩展名可能导致文件无法正常打开。",
            source.name,
        )
        if not accepted:
            return

        result = self.shell_file_service.rename_path(source, new_name)
        if not self.show_shell_result(result, "重命名失败"):
            self.record_shell_operation(result, box_index, app_index, app)
            return

        old_path = str(source)
        new_path = result.destination_path
        self.remember_state(f"重命名“{source.name}”")
        changed_apps = []
        for box in self.config.get("boxes", []):
            for item in box.get("apps", []):
                if str(item.get("path", "")).casefold() == old_path.casefold():
                    changed_apps.append((item, dict(item)))
                    item["path"] = new_path
                    item["name"] = clean_shortcut_name(Path(new_path))

        if save_config(self.config):
            self.record_shell_operation(result, box_index, app_index, app)
            self.refresh_after_file_action()
            return

        rollback = self.shell_file_service.rename_path(new_path, source.name)
        for item, previous in changed_apps:
            item.clear()
            item.update(previous)
        self.undo_stack.pop()
        save_config(self.config)
        self.refresh_after_file_action()
        if rollback.ok:
            show_warning(self, "保存失败", "文件已改回原名，因为配置保存失败。")
        else:
            show_warning(self, "保存失败", "文件已重命名，但配置保存失败；请检查配置文件权限后手动同步。")

    def move_app_out_of_box(self, box_index, app_index):
        app = self.app_at(box_index, app_index)
        if not app:
            return
        path = app.get("path", "")
        if app.get("kind") == "reference" or not self.is_managed_app_path(path):
            if not ask_confirmation(self, "从收纳盒移除", "此操作只会从收纳盒中移除索引，不会删除原文件。"):
                return
            self.remove_app_index_from_config(box_index, app_index, "移除引用项目", "remove_reference")
            return

        destination = QFileDialog.getExistingDirectory(self, "选择移出目标目录", str(preferred_desktop_dir()))
        if not destination:
            return

        result = self.shell_file_service.move_out(path, destination)
        if not self.show_shell_result(result, "移出失败"):
            self.record_shell_operation(result, box_index, app_index, app)
            return

        self.remember_state(f"移出“{Path(path).name}”")
        if not box_model.remove_app(self.config, box_index, app_index):
            self.undo_stack.pop()
            return
        if save_config(self.config):
            self.record_shell_operation(result, box_index, app_index, app)
            self.refresh_after_file_action()
            return

        show_warning(self, "保存失败", "文件已移出，但配置保存失败；收纳盒可能仍显示旧索引，请手动同步。")
        self.record_shell_operation(result, box_index, app_index, app)
        self.refresh_after_file_action()

    def recycle_app_item(self, box_index, app_index):
        app = self.app_at(box_index, app_index)
        if not app:
            return
        path = app.get("path", "")
        if not ask_confirmation(self, "删除到回收站", f"确定要将“{Path(path).name}”移动到 Windows 回收站吗？"):
            return

        result = self.shell_file_service.move_to_recycle_bin(path)
        if not self.show_shell_result(result, "删除失败"):
            self.record_shell_operation(result, box_index, app_index, app)
            return

        self.remember_state(f"删除到回收站“{Path(path).name}”")
        if not box_model.remove_app(self.config, box_index, app_index):
            self.undo_stack.pop()
            return
        if save_config(self.config):
            self.record_shell_operation(result, box_index, app_index, app)
            self.refresh_after_file_action()
            return

        show_warning(self, "保存失败", "文件已进入回收站，但配置保存失败；请手动同步收纳盒。")
        self.record_shell_operation(result, box_index, app_index, app)
        self.refresh_after_file_action()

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

        operations = []
        reference_entries = []
        for entry in entries:
            if isinstance(entry, dict):
                box_model.add_app_entry(self.config, target_box_index, entry)
                if entry.get("kind") == "reference":
                    reference_entries.append(entry)
                continue

            target, previous_path, operation = entry
            self.add_app_to_box(
                target_box_index,
                Path(target),
                Path(previous_path) if previous_path else None,
            )
            if operation:
                operations.append(operation)
        self.attach_file_operations_to_last_undo(operations)

        save_config(self.config)
        self.update_desktop_status()
        self.show_box(self.current_box_index)
        self.refresh_container_windows()
        self.refresh_file_sync_watches()

        moved = sum(op.get("kind") == "move" and op.get("status") == "completed" for op in operations)
        copied = sum(op.get("kind") == "copy" for op in operations)
        summary = f"已移入 {moved} 个，已复制 {copied} 个，仅引用 {len(reference_entries)} 个，失败 {len(failed)} 个"
        self.desktop_status_label.setText(("已取消；" if cancelled else "") + summary)
        details = []
        if reference_entries:
            details.append("以下项目仅添加引用，原文件和桌面图标仍保留：")
            details.extend(
                f"{entry.get('name', '未命名')}：{entry.get('reference_reason') or '仅引用原位置'}"
                for entry in reference_entries[:8]
            )
        if failed:
            details.append("以下项目未完成收纳，请检查后重试：")
            details.extend(failed[:8])
            show_warning(self, "部分项目未完成收纳", summary + "\n\n" + "\n".join(details))
        elif reference_entries:
            show_info(self, "部分项目仅添加引用", summary + "\n\n" + "\n".join(details))

    def clear_app_grid(self):
        self.search_result_buttons = []
        self.search_result_index = -1
        while self.app_grid.count():
            item = self.app_grid.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

    def handle_search_text_changed(self, text):
        query = text.strip()
        if query:
            self.show_search_results(query)
        else:
            self.show_box(self.current_box_index)

    def show_search_results(self, query):
        results = search_config_apps(self.config, query)
        self.clear_app_grid()

        title = QLabel(f"搜索结果：{len(results)} 个")
        title.setObjectName("sectionTitle")
        columns = self.app_grid_columns(160, 1, 5)
        self.app_grid.addWidget(title, 0, 0, 1, columns)
        if not results:
            empty = QLabel("没有找到匹配项目。")
            empty.setObjectName("emptyState")
            empty.setAlignment(Qt.AlignCenter)
            self.app_grid.addWidget(empty, 1, 0, 1, columns)
            return

        for result_index, result in enumerate(results):
            app = result["app"]
            button = self.create_app_button(
                app.get("name", "未命名"),
                app.get("path", ""),
                result["box_index"],
                result["app_index"],
            )
            button.setToolTip(
                f"收纳盒：{result['box_name']}\n{self.app_detail_text(app.get('path', ''))}"
            )
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.installEventFilter(self)
            self.search_result_buttons.append(button)
            self.app_grid.addWidget(button, 1 + result_index // columns, result_index % columns)

    def move_search_selection(self, step):
        if not self.search_result_buttons:
            return
        self.search_result_index = (self.search_result_index + step) % len(self.search_result_buttons)
        button = self.search_result_buttons[self.search_result_index]
        button.setFocus()
        self.app_area.ensureWidgetVisible(button)

    def activate_search_selection(self, reveal=False):
        if not self.search_result_buttons:
            return
        index = self.search_result_index if self.search_result_index >= 0 else 0
        button = self.search_result_buttons[index]
        if reveal:
            self.open_containing_folder(button.path)
        else:
            self.open_target(button.path)

    def open_target(self, path):
        if not path:
            show_warning(self, "错误", "这个快捷方式没有路径")
            return

        path = os.path.expandvars(os.path.expanduser(path))
        if path.casefold().startswith("shell:"):
            self.open_system_target(path)
            return

        result = self.shell_file_service.open_path(Path(path))
        self.show_shell_result(result, "打开失败")

    def open_system_target(self, path):
        result = self.shell_file_service.open_path(path)
        self.show_shell_result(result, "打开失败")

    def show_folder_contents(self, folder):
        folder = Path(folder)
        try:
            entries, truncated = list_folder_entries(folder)
        except (OSError, ValueError) as error:
            show_warning(self, "读取文件夹失败", str(error))
            return

        dialog = FolderBrowserDialog(folder, entries, truncated, self)
        if dialog.exec() != QDialog.Accepted:
            return
        if dialog.open_in_explorer:
            self.open_system_target(folder)
        elif dialog.chosen_path:
            self.open_target(dialog.chosen_path)

    def restart_application(self):
        if self.code_reload_service:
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
            shortcuts.extend(
                sorted(
                    (
                        path
                        for path in shortcut_files(folder, include_all=True)
                        if not is_storage_root(path)
                    ),
                    key=lambda item: item.name.casefold(),
                )
            )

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
        if selected_shortcuts:
            self.add_external_paths_to_box(target_box_index, selected_shortcuts)

    def restore_desktop_shortcuts(self):
        shortcuts = sorted(storage_items(), key=lambda item: item.name.casefold())
        if not shortcuts:
            show_info(self, "恢复桌面项目", "还没有收纳过的项目。")
            return

        desktop = preferred_desktop_dir()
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
        operations = []
        if selected_shortcuts:
            self.remember_state("恢复桌面项目")
        for source in selected_shortcuts:
            try:
                target = unique_path(desktop, source.name)
                operation = self.file_transaction_service.transfer(source, target, move=True)
                operations.append(operation)
                moved += 1
            except Exception as error:
                failed.append(f"{source.name}: {error}")
        self.attach_file_operations_to_last_undo(operations)

        self.rescan_desktop()

        if failed:
            show_warning(
                self,
                "恢复完成，但有失败项",
                f"已恢复 {moved} 个项目。\n\n失败项：\n" + "\n".join(failed[:8]),
            )
        else:
            show_info(self, "恢复完成", f"已恢复 {moved} 个项目到桌面。")

    def open_storage_folder(self):
        try:
            SHORTCUT_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            show_warning(self, "打开失败", str(error))
            return
        result = self.shell_file_service.open_path(SHORTCUT_STORAGE_DIR)
        self.show_shell_result(result, "打开失败")

    def migrate_legacy_storage(self):
        sources = legacy_storage_items()
        if not sources:
            show_info(self, "迁移旧仓库", "旧隐藏仓库中没有需要迁移的文件。")
            return

        if not ask_confirmation(
            self,
            "迁移旧仓库",
            f"将旧隐藏仓库中的 {len(sources)} 个项目移动到桌面可见文件夹：\n"
            f"{SHORTCUT_STORAGE_DIR}\n\n迁移使用校验事务，原有收纳盒分类会保留。",
        ):
            return

        SHORTCUT_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        if self.file_sync_service:
            self.file_sync_service.pause()
        operations = []
        failed = []
        self.remember_state("迁移旧隐藏仓库")
        try:
            for source in sources:
                try:
                    target = unique_path(SHORTCUT_STORAGE_DIR, source.name)
                    operation = self.file_transaction_service.transfer(source, target, move=True)
                    rewrite_indexed_path_prefix(self.config, source, target)
                    operations.append(operation)
                except Exception as error:
                    failed.append(f"{source.name}: {error}")
            self.attach_file_operations_to_last_undo(operations)
            save_config(self.config)
        finally:
            if self.file_sync_service:
                self.file_sync_service.resume()

        self.sync_desktop(show_message=False)
        if failed:
            show_warning(
                self,
                "迁移完成，但有失败项",
                f"已迁移 {len(operations)} 个项目。\n\n失败项：\n" + "\n".join(failed[:8]),
            )
        else:
            show_info(self, "迁移完成", f"已将 {len(operations)} 个项目迁移到：\n{SHORTCUT_STORAGE_DIR}")

    def show_recovery_center(self):
        self.sync_desktop(show_message=False)
        unindexed = unindexed_storage_items(self.config)
        missing = missing_indexed_items(self.config)
        incomplete_operations = FileOperationJournal(FILE_OPERATION_LOG_PATH).incomplete()
        recovery_box = next(
            (box for box in self.config.get("boxes", []) if box.get("name") == RECOVERY_BOX_NAME),
            None,
        )
        recovery_count = len(recovery_box.get("apps", [])) if recovery_box else 0
        legacy_count = len(legacy_storage_items())

        lines = [
            f"旧隐藏仓库待迁移：{legacy_count} 个项目",
            f"待恢复分类：{recovery_count} 个项目",
            f"仓库中未建立索引：{len(unindexed)} 个项目",
            f"索引存在但文件缺失：{len(missing)} 个项目",
            f"需要检查的中断操作：{len(incomplete_operations)} 条",
        ]
        if unindexed:
            lines.append("\n未索引：" + "、".join(path.name for path in unindexed[:8]))
        if missing:
            lines.append("\n文件缺失：" + "、".join(item.get("name", "未命名") for item in missing[:8]))
        if incomplete_operations:
            lines.append(
                "\n中断操作："
                + "、".join(Path(item.get("target", "")).name or item.get("id", "") for item in incomplete_operations[:8])
            )
        if recovery_count:
            lines.append("\n待恢复项目已安全保留，可在“待恢复”收纳盒中查看或恢复到桌面。")
        elif not unindexed and not missing:
            lines.append("\n当前文件仓库与索引一致。")

        recovery_buttons = [
            ("关闭", "close", False),
            ("操作历史", "history", False),
            ("打开文件仓库", "open", False),
        ]
        if legacy_count:
            recovery_buttons.append(("迁移旧仓库", "migrate", True))
        recovery_buttons.append(("恢复到桌面", "restore", True))

        dialog = PopupDialog(
            "文件恢复中心",
            "\n".join(lines),
            recovery_buttons,
            self,
        )
        if dialog.exec() != QDialog.Accepted:
            return
        if dialog.chosen_value == "open":
            self.open_storage_folder()
        elif dialog.chosen_value == "restore":
            self.restore_desktop_shortcuts()
        elif dialog.chosen_value == "migrate":
            self.migrate_legacy_storage()
        elif dialog.chosen_value == "history":
            self.show_operation_history()

    def show_operation_history(self):
        operations = FileOperationJournal(FILE_OPERATION_LOG_PATH).latest_states()
        if not operations:
            show_info(self, "文件操作历史", "还没有文件移动或复制记录。")
            return

        kind_names = {"move": "移动", "copy": "复制", "undo_copy": "撤销复制"}
        status_names = {
            "started": "处理中",
            "committed": "已提交待确认",
            "completed": "完成",
            "cancelled": "已取消",
            "failed": "失败",
        }
        lines = []
        for operation in reversed(operations[-15:]):
            source = Path(operation.get("source", "")).name or operation.get("source", "")
            target = Path(operation.get("target", "")).name or operation.get("target", "")
            lines.append(
                f"{operation.get('created_at', '')}  "
                f"{kind_names.get(operation.get('kind'), operation.get('kind', '操作'))}  "
                f"{status_names.get(operation.get('status'), operation.get('status', '未知'))}\n"
                f"{source} → {target}"
            )
        show_info(self, "文件操作历史", "\n\n".join(lines))

    def open_config_file(self):
        try:
            os.startfile(str(CONFIG_PATH))
        except Exception as error:
            show_warning(self, "错误", str(error))

    def export_config_bundle(self):
        default_path = preferred_desktop_dir() / "桌面助手配置备份.json"
        path, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "导出配置与布局",
            str(default_path),
            "JSON 文件 (*.json)",
        )
        if not path:
            return

        bundle = {
            "format": "desktop-assistant-backup",
            "version": 1,
            "config": deepcopy(self.config),
        }
        target = Path(path)
        temporary = target.with_suffix(target.suffix + ".tmp")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(
                json.dumps(bundle, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(temporary, target)
        except (OSError, TypeError, ValueError) as error:
            if temporary.exists():
                temporary.unlink()
            show_warning(self, "导出失败", str(error))
            return
        show_info(self, "导出完成", f"配置、分类和布局已导出到：\n{target}")

    def import_config_bundle(self):
        path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "导入配置与布局",
            str(preferred_desktop_dir()),
            "JSON 文件 (*.json)",
        )
        if not path:
            return

        try:
            bundle = json.loads(Path(path).read_text(encoding="utf-8"))
            imported = bundle.get("config") if isinstance(bundle, dict) else None
            if not isinstance(imported, dict):
                raise ValueError("这不是有效的桌面助手配置备份。")
            imported, _changed = normalize_config(imported)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
            show_warning(self, "导入失败", str(error))
            return

        if not ask_confirmation(
            self,
            "导入配置与布局",
            "导入会替换当前分类、索引和布局设置，但不会移动或删除真实文件。\n"
            "当前配置会由保存机制自动备份。确定继续吗？",
        ):
            return

        previous_config = self.config
        self.config = imported
        self.bind_config_services()
        if not save_config(self.config):
            self.config = previous_config
            self.bind_config_services()
            show_warning(self, "导入失败", "配置无法写入，当前文件未被替换。")
            return
        self.current_box_index = ALL_BOXES_VIEW_INDEX
        self.control_collapsed = bool(self.config.get("control_panel", {}).get("collapsed", False))
        self.apply_control_collapsed(self.control_collapsed, save=False)
        self.update_layout_lock_button()
        self.restore_window_position()
        self.update_desktop_status()
        self.rebuild_container_windows()
        self.show_box(self.current_box_index)
        self.refresh_file_sync_watches()
        show_info(self, "导入完成", "配置、分类和布局已恢复。")

    def reload_config(self):
        self.config = load_config()
        self.bind_config_services()
        if self.current_box_index >= 0:
            self.current_box_index = min(self.current_box_index, len(self.config.get("boxes", [])) - 1)
        self.update_layout_lock_button()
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
        self.schedule_automatic_layout_snapshot()

    def handle_screen_changed(self):
        self.restore_window_position()
        QTimer.singleShot(250, self.finish_screen_layout_update)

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
        if self.layout_locked():
            self.unsetCursor()
            return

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
        if self.layout_locked():
            return False

        self.resize_edges = self.edges_at_global_pos(global_pos)
        if not self.resize_edges:
            return False

        self.remember_state("调整控制面板布局")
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
        if event.type() == QEvent.Type.KeyPress and (
            watched is getattr(self, "search_input", None) or watched in self.search_result_buttons
        ):
            if event.key() == Qt.Key.Key_Down:
                self.move_search_selection(1)
                return True
            if event.key() == Qt.Key.Key_Up:
                self.move_search_selection(-1)
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                reveal = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
                self.activate_search_selection(reveal)
                return True
            if event.key() == Qt.Key.Key_Escape:
                self.hide_to_tray()
                return True

        if watched is getattr(self, "saved_layout_menu", None):
            if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.RightButton:
                action = watched.actionAt(event.pos())
                layouts = getattr(self, "saved_layout_menu_layouts", None)
                if action and isinstance(layouts, list):
                    index = action.data()
                    if isinstance(index, int) and 0 <= index < len(layouts):
                        layout = layouts[index]
                        watched.close()
                        self.delete_saved_layout(layout)
                        return True

        if event.type() == QEvent.Type.Leave and not self.resizing and not self.dragging:
            self.unsetCursor()

        if event.type() in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
            if self.accepts_app_drop(watched, event):
                self.set_drag_target_button(watched if isinstance(watched, AppButton) else None)
                event.acceptProposedAction()
                return True

        if event.type() == QEvent.Type.DragLeave:
            if watched in self.current_app_drop_widgets() or watched is self.drag_target_button:
                self.clear_drag_target_button()
                return True

        if event.type() == QEvent.Type.Drop:
            if self.handle_app_drop(event, watched):
                return True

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
            if watched in (self.title_bar, self.title_label) and event.button() == Qt.LeftButton and not self.layout_locked():
                self.remember_state("调整控制面板布局")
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

        if (
            event.button() == Qt.LeftButton
            and not self.layout_locked()
            and self.title_bar.geometry().contains(event.position().toPoint())
        ):
            self.remember_state("调整控制面板布局")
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
            query = self.search_input.text().strip() if hasattr(self, "search_input") else ""
            if query:
                self.show_search_results(query)
            else:
                self.show_box(self.current_box_index)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.setStyleSheet(POPUP_MENU_STYLE)

        recovery_action = QAction("文件恢复中心", self)
        recovery_action.triggered.connect(self.show_recovery_center)

        open_config_action = QAction("打开收纳配置文件", self)
        open_config_action.triggered.connect(self.open_config_file)

        toggle_containers_action = QAction("显示/隐藏全部收纳盒", self)
        toggle_containers_action.triggered.connect(self.toggle_container_windows)

        lock_layout_action = QAction("解锁布局" if self.layout_locked() else "锁定布局", self)
        lock_layout_action.triggered.connect(self.toggle_layout_lock)

        autostart_action = QAction("取消开机自启" if self.autostart_enabled() else "开启开机自启", self)
        autostart_action.triggered.connect(self.toggle_autostart)

        save_layout_action = QAction("保存当前布局", self)
        save_layout_action.triggered.connect(lambda checked=False: self.save_layout(show_message=True))

        apply_layout_action = QAction("应用保存布局", self)
        apply_layout_action.triggered.connect(self.apply_saved_layout)

        undo_action = QAction("撤销上一步", self)
        undo_action.triggered.connect(self.undo_last_change)

        menu.addAction(recovery_action)
        if self.current_box_index >= 0:
            self.add_sort_actions(menu, self.current_box_index)
        menu.addSeparator()
        menu.addAction(toggle_containers_action)
        menu.addAction(lock_layout_action)
        menu.addAction(autostart_action)
        menu.addAction(save_layout_action)
        menu.addAction(apply_layout_action)
        menu.addAction(undo_action)
        menu.addSeparator()
        menu.addAction(open_config_action)
        if self.developer_mode():
            reload_action = QAction("重新加载配置", self)
            reload_action.triggered.connect(self.reload_config)
            restart_action = QAction("重启加载新代码", self)
            restart_action.triggered.connect(self.restart_application)
            menu.addAction(reload_action)
            menu.addAction(restart_action)
        menu.exec(event.globalPos())

    def closeEvent(self, event):
        self.save_window_position()
        close_to_tray = bool(self.config.get("close_to_tray", True))
        if not self._force_quit and close_to_tray and hasattr(self, "tray_icon") and self.tray_icon.isVisible():
            event.ignore()
            self.hide_to_tray()
            if not self._tray_notice_shown and QSystemTrayIcon.isSystemTrayAvailable():
                self.tray_icon.showMessage(
                    "桌面助手仍在运行",
                    "可点击托盘图标或按 Ctrl+Shift+Space 重新显示。",
                    QSystemTrayIcon.MessageIcon.Information,
                    2500,
                )
                self._tray_notice_shown = True
                self.config["tray_notification_shown"] = True
                save_config(self.config)
            return

        self._force_quit = True
        self.is_explicit_exit = True
        self.shutdown_runtime_resources()
        self.unregister_global_hotkey()
        if hasattr(self, "tray_icon") and QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon.hide()
        event.accept()
        app = QApplication.instance()
        if app:
            QTimer.singleShot(0, app.quit)
