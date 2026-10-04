from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QVBoxLayout, QWidget

from desktop_assistant import box_model
from desktop_assistant.constants import ALL_BOXES_VIEW_INDEX
from desktop_assistant.dialogs import ask_color, show_warning
from desktop_assistant.storage import save_config
from desktop_assistant.styles import POPUP_MENU_STYLE
from desktop_assistant.widgets import APP_MIME_TYPE, AppButton, ContainerTabButton, DragScrollBar


class CategoryContainer(QWidget):
    RESIZE_MARGIN = 8
    MIN_WIDTH = 180
    MIN_HEIGHT = 130

    def __init__(self, assistant, member_indices):
        super().__init__()
        self.assistant = assistant
        self.member_indices = list(member_indices)
        self.box_index = self.member_indices[0]
        self.container_key = box_model.group_key_for_indices(self.assistant.config, self.member_indices)
        self.dragging = False
        self.drag_position = QPoint()
        self.resizing = False
        self.resize_edges = set()
        self.resize_start_geometry = None
        self.resize_start_position = QPoint()
        self.expanded_size = QSize(360, 230)
        self.collapsed = False
        self.ready_to_save_geometry = False
        self.drag_target_button = None

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAcceptDrops(True)

        self.root_layout = QVBoxLayout()
        self.root_layout.setContentsMargins(0, 0, 0, 0)

        self.panel = QFrame()
        self.panel.setObjectName("floatingContainer")
        self.panel.setAcceptDrops(True)
        panel_layout = QVBoxLayout()
        panel_layout.setContentsMargins(1, 1, 1, 1)
        panel_layout.setSpacing(0)

        self.header = QWidget()
        self.header.setObjectName("containerHeader")
        self.header.setAcceptDrops(True)
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(8, 0, 6, 0)
        header_layout.setSpacing(4)

        self.title_label = QLabel()
        self.title_label.setObjectName("containerTitle")

        self.color_button = QPushButton()
        self.color_button.setObjectName("containerColorButton")
        self.color_button.setFixedSize(18, 18)
        self.color_button.setToolTip("选择标题颜色")
        self.color_button.clicked.connect(self.choose_title_color)

        self.count_label = QLabel()
        self.count_label.setObjectName("containerCount")

        self.menu_button = QPushButton("≡")
        self.menu_button.setObjectName("containerToolButton")
        self.menu_button.setFixedSize(20, 20)
        self.menu_button.clicked.connect(lambda checked=False: self.show_container_menu())

        self.min_button = QPushButton("⌃")
        self.min_button.setObjectName("containerToolButton")
        self.min_button.setFixedSize(20, 20)
        self.min_button.setToolTip("隐藏/显示里面的软件")
        self.min_button.clicked.connect(self.toggle_collapsed)

        header_layout.addWidget(self.title_label)
        header_layout.addWidget(self.color_button)
        header_layout.addWidget(self.count_label)
        header_layout.addStretch()
        header_layout.addWidget(self.min_button)
        header_layout.addWidget(self.menu_button)
        self.header.setLayout(header_layout)

        self.tab_bar = QFrame()
        self.tab_bar.setObjectName("containerTabBar")
        self.tab_bar.setAcceptDrops(True)
        self.tab_layout = QHBoxLayout()
        self.tab_layout.setContentsMargins(0, 0, 0, 0)
        self.tab_layout.setSpacing(0)
        self.tab_bar.setLayout(self.tab_layout)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setObjectName("containerScrollArea")
        self.scroll_area.setAcceptDrops(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setAutoFillBackground(False)
        self.scroll_area.setAttribute(Qt.WA_TranslucentBackground, True)
        self.scroll_area.setVerticalScrollBar(DragScrollBar(Qt.Vertical, self.scroll_area))
        self.scroll_area.setHorizontalScrollBar(DragScrollBar(Qt.Horizontal, self.scroll_area))
        self.scroll_area.viewport().setAcceptDrops(True)
        self.scroll_area.viewport().setAutoFillBackground(False)
        self.scroll_area.viewport().setAttribute(Qt.WA_TranslucentBackground, True)

        self.app_container = QWidget()
        self.app_container.setObjectName("containerAppContainer")
        self.app_container.setAcceptDrops(True)
        self.app_container.setAutoFillBackground(False)
        self.app_container.setAttribute(Qt.WA_TranslucentBackground, True)
        self.app_grid = QGridLayout()
        self.app_grid.setContentsMargins(12, 10, 12, 12)
        self.app_grid.setHorizontalSpacing(10)
        self.app_grid.setVerticalSpacing(12)
        self.app_container.setLayout(self.app_grid)
        self.scroll_area.setWidget(self.app_container)

        self.grip_bar = QWidget()
        self.grip_bar.setObjectName("containerGripBar")
        self.grip_bar.setAutoFillBackground(False)
        self.grip_bar.setAttribute(Qt.WA_TranslucentBackground, True)
        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(0, 0, 0, 0)
        self.grip_bar.setLayout(grip_row)

        panel_layout.addWidget(self.header)
        panel_layout.addWidget(self.tab_bar)
        panel_layout.addWidget(self.scroll_area, 1)
        panel_layout.addWidget(self.grip_bar)
        self.panel.setLayout(panel_layout)

        self.root_layout.addWidget(self.panel)
        self.setLayout(self.root_layout)
        self.apply_style()
        for widget in (self, self.panel, self.header, self.tab_bar, self.scroll_area, self.scroll_area.viewport(), self.app_container):
            widget.setMouseTracking(True)
            widget.installEventFilter(self)
        self.restore_geometry()
        self.refresh()
        self.ready_to_save_geometry = True

    def apply_style(self):
        self.setStyleSheet(
            """
            QFrame#floatingContainer {
                background-color: rgba(248, 252, 255, 64);
                border: 1px solid rgba(255, 255, 255, 190);
                border-radius: 8px;
            }

            QWidget#containerHeader {
                background-color: rgba(255, 255, 255, 78);
                border-bottom: 1px solid rgba(255, 255, 255, 145);
                min-height: 30px;
                max-height: 30px;
            }

            QFrame#containerTabBar {
                background-color: rgba(255, 255, 255, 52);
                border-bottom: 1px solid rgba(255, 255, 255, 96);
                min-height: 30px;
                max-height: 30px;
            }

            QLabel#containerTitle {
                color: #111111;
                font-size: 15px;
                font-weight: 800;
            }

            QLabel#containerCount {
                color: #111111;
                font-size: 11px;
            }

            QLabel#activeContainerTab {
                color: #111111;
                font-size: 12px;
                font-weight: 700;
            }

            QPushButton#containerTabButton,
            QPushButton#activeContainerTabButton {
                background-color: transparent;
                color: #111111;
                border: 0;
                border-right: 1px solid rgba(255, 255, 255, 96);
                border-radius: 0;
                padding: 0 10px;
                font-size: 12px;
                min-height: 30px;
                max-height: 30px;
                min-width: 0;
            }

            QPushButton#activeContainerTabButton {
                background-color: rgba(255, 255, 255, 96);
                font-weight: 700;
            }

            QPushButton#containerTabButton:hover {
                background-color: rgba(255, 255, 255, 66);
            }

            QScrollArea#containerScrollArea {
                background: transparent;
                background-color: transparent;
                border: 0;
            }

            QScrollArea#containerScrollArea QScrollBar:vertical {
                background-color: rgba(255, 255, 255, 32);
                border: 0;
                width: 12px;
                margin: 0;
            }

            QScrollArea#containerScrollArea QScrollBar::handle:vertical {
                background-color: rgba(17, 24, 39, 96);
                border-radius: 5px;
                min-height: 32px;
                margin: 1px 2px;
            }

            QScrollArea#containerScrollArea QScrollBar::handle:vertical:hover {
                background-color: rgba(17, 24, 39, 142);
            }

            QScrollArea#containerScrollArea QScrollBar::add-line:vertical,
            QScrollArea#containerScrollArea QScrollBar::sub-line:vertical {
                height: 0;
                width: 0;
            }

            QScrollArea#containerScrollArea QScrollBar::add-page:vertical,
            QScrollArea#containerScrollArea QScrollBar::sub-page:vertical {
                background: transparent;
            }

            QScrollArea#containerScrollArea QWidget {
                background: transparent;
                background-color: transparent;
            }

            QWidget#containerAppContainer {
                background: transparent;
                background-color: transparent;
            }

            QWidget#containerGripBar {
                background: transparent;
                background-color: transparent;
                min-height: 12px;
                max-height: 12px;
            }

            QPushButton#containerToolButton {
                background-color: transparent;
                color: #111111;
                border: 0;
                border-radius: 5px;
                padding: 0;
                font-size: 14px;
            }

            QPushButton#containerToolButton:hover {
                background-color: rgba(255, 255, 255, 76);
            }

            QPushButton#containerToolButton:disabled {
                color: rgba(17, 17, 17, 70);
                background-color: rgba(255, 255, 255, 12);
            }

            QPushButton#containerColorButton {
                border: 1px solid rgba(17, 24, 39, 120);
                border-radius: 9px;
                padding: 0;
                min-width: 18px;
                max-width: 18px;
                min-height: 18px;
                max-height: 18px;
            }

            QToolButton#appButton {
                background-color: rgba(255, 255, 255, 22);
                color: #111111;
                border: 0;
                border-radius: 7px;
                font-size: 12px;
                padding: 4px;
                min-width: 82px;
                min-height: 78px;
                max-width: 96px;
                max-height: 86px;
            }

            QToolButton#appButton:hover {
                background-color: rgba(255, 255, 255, 72);
            }

            QToolButton#appButton[dragTarget="true"],
            QToolButton#appRowButton[dragTarget="true"] {
                background-color: rgba(226, 242, 255, 210);
                border: 2px solid rgba(49, 133, 255, 230);
            }

            QToolButton#appRowButton {
                background-color: rgba(255, 255, 255, 18);
                color: #111111;
                border: 0;
                border-radius: 6px;
                font-size: 12px;
                padding: 5px 6px;
                text-align: left;
                min-height: 40px;
            }

            QToolButton#appRowButton:hover {
                background-color: rgba(255, 255, 255, 72);
            }
            """
        )

    def restore_geometry(self):
        containers = self.assistant.config.setdefault("containers", {})
        cfg = containers.get(self.container_key, {})
        collapsed = bool(cfg.get("collapsed", False))
        if cfg:
            screen = QGuiApplication.primaryScreen()
            geo = screen.availableGeometry() if screen else None
            width = int(cfg.get("width", 360))
            height = int(cfg.get("height", 230))
            expanded_width = int(cfg.get("expanded_width", width))
            expanded_height = int(cfg.get("expanded_height", height if not collapsed else 230))

            if geo and "x_ratio" in cfg and "y_ratio" in cfg:
                width_ratio = float(cfg.get("width_ratio", 0))
                height_ratio = float(cfg.get("height_ratio", 0))
                expanded_width_ratio = float(cfg.get("expanded_width_ratio", width_ratio))
                expanded_height_ratio = float(cfg.get("expanded_height_ratio", height_ratio))

                if width_ratio > 0:
                    width = int(geo.width() * width_ratio)
                if height_ratio > 0:
                    height = int(geo.height() * height_ratio)
                if expanded_width_ratio > 0:
                    expanded_width = int(geo.width() * expanded_width_ratio)
                if expanded_height_ratio > 0:
                    expanded_height = int(geo.height() * expanded_height_ratio)

                width = min(max(width, self.MIN_WIDTH), max(self.MIN_WIDTH, geo.width()))
                height = min(max(height, self.minimum_resize_height()), max(self.minimum_resize_height(), geo.height()))
                expanded_width = min(max(expanded_width, self.MIN_WIDTH), max(self.MIN_WIDTH, geo.width()))
                expanded_height = min(max(expanded_height, self.MIN_HEIGHT), max(self.MIN_HEIGHT, geo.height()))

                max_x_space = max(1, geo.width() - width)
                max_y_space = max(1, geo.height() - height)
                x = geo.left() + int(max_x_space * float(cfg.get("x_ratio", 0)))
                y = geo.top() + int(max_y_space * float(cfg.get("y_ratio", 0)))
                x = max(geo.left(), min(x, geo.right() - width + 1))
                y = max(geo.top(), min(y, geo.bottom() - height + 1))
            else:
                x = int(cfg.get("x", 80))
                y = int(cfg.get("y", 80))

            self.expanded_size = QSize(
                expanded_width,
                expanded_height,
            )
            self.resize(width, height)
            self.move(x, y)
            self.set_collapsed(collapsed, save=False)
            return

        screen = QGuiApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None
        width = 360
        height = 230
        if geo:
            x = geo.left() + 24 + (self.box_index % 2) * (width + 18)
            y = geo.top() + 24 + (self.box_index // 2) * (height + 18)
        else:
            x = 80 + self.box_index * 30
            y = 80 + self.box_index * 30
        self.resize(width, height)
        self.expanded_size = QSize(width, height)
        self.move(x, y)

    def save_geometry(self):
        self.container_key = box_model.group_key_for_indices(self.assistant.config, self.member_indices)
        cfg = self.assistant.config.setdefault("containers", {}).setdefault(self.container_key, {})
        geometry = {
            "x": self.x(),
            "y": self.y(),
            "width": self.width(),
            "height": self.height(),
            "collapsed": self.is_collapsed(),
            "expanded_width": self.expanded_size.width(),
            "expanded_height": self.expanded_size.height(),
        }

        screen = self.screen() or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None
        if geo:
            max_x_space = max(1, geo.width() - self.width())
            max_y_space = max(1, geo.height() - self.height())
            geometry.update(
                {
                    "screen_width": geo.width(),
                    "screen_height": geo.height(),
                    "x_ratio": max(0, min(1, (self.x() - geo.left()) / max_x_space)),
                    "y_ratio": max(0, min(1, (self.y() - geo.top()) / max_y_space)),
                    "width_ratio": max(0, min(1, self.width() / max(1, geo.width()))),
                    "height_ratio": max(0, min(1, self.height() / max(1, geo.height()))),
                    "expanded_width_ratio": max(0, min(1, self.expanded_size.width() / max(1, geo.width()))),
                    "expanded_height_ratio": max(0, min(1, self.expanded_size.height() / max(1, geo.height()))),
                }
            )

        cfg.update(geometry)
        save_config(self.assistant.config)
        self.assistant.schedule_automatic_layout_snapshot()

    def is_collapsed(self):
        return self.collapsed

    def collapsed_height(self):
        return 64

    def minimum_resize_height(self):
        return self.collapsed_height() if self.is_collapsed() else self.MIN_HEIGHT

    def edges_at_global_pos(self, global_pos):
        local_pos = self.mapFromGlobal(global_pos)
        edges = set()

        if local_pos.x() <= self.RESIZE_MARGIN:
            edges.add("left")
        elif local_pos.x() >= self.width() - self.RESIZE_MARGIN:
            edges.add("right")

        if local_pos.y() <= self.RESIZE_MARGIN:
            edges.add("top")
        elif local_pos.y() >= self.height() - self.RESIZE_MARGIN:
            edges.add("bottom")

        return edges

    def update_resize_cursor(self, global_pos):
        if self.assistant.layout_locked():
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
        if self.assistant.layout_locked():
            return False

        self.resize_edges = self.edges_at_global_pos(global_pos)
        if not self.resize_edges:
            return False

        self.assistant.remember_state("调整收纳盒布局")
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
        min_height = self.minimum_resize_height()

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

        if self.is_collapsed():
            height = self.collapsed_height()
            if "top" in self.resize_edges:
                y = start.y() + start.height() - height

        snapped = self.assistant.snap_container_resize_geometry(
            self,
            QRect(x, y, width, height),
            self.resize_edges,
            self.MIN_WIDTH,
            min_height,
        )
        self.setGeometry(snapped)

    def finish_resize(self):
        if not self.resizing:
            return

        self.resizing = False
        self.resize_edges = set()
        self.resize_start_geometry = None
        if not self.is_collapsed():
            self.expanded_size = self.size()
        self.save_geometry()
        self.unsetCursor()

    def set_collapsed(self, collapsed, save=True):
        if collapsed == self.collapsed:
            return

        if collapsed:
            if self.height() > self.collapsed_height() + 6:
                self.expanded_size = self.size()
            self.scroll_area.hide()
            self.grip_bar.hide()
            self.setFixedHeight(self.collapsed_height())
            self.min_button.setText("⌄")
        else:
            self.setMinimumHeight(0)
            self.setMaximumHeight(16777215)
            self.scroll_area.show()
            self.grip_bar.show()
            self.resize(max(self.width(), self.expanded_size.width()), self.expanded_size.height())
            self.min_button.setText("⌃")

        self.collapsed = collapsed
        if save:
            self.save_geometry()

    def toggle_collapsed(self):
        self.set_collapsed(not self.is_collapsed())

    def toggle_view_mode(self):
        self.assistant.toggle_box_view_mode(self.box_index)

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

    def show_container_menu(self, global_pos=None):
        menu = QMenu(self)
        menu.setStyleSheet(POPUP_MENU_STYLE)
        box = self.current_box()
        box_name = box.get("name", "未命名") if box else "未命名"

        lock_action = QAction("解锁布局" if self.assistant.layout_locked() else "锁定布局", self)
        lock_action.triggered.connect(self.assistant.toggle_layout_lock)

        toggle_action = QAction("显示里面的软件" if self.is_collapsed() else "隐藏里面的软件", self)
        toggle_action.triggered.connect(self.toggle_collapsed)

        refresh_action = QAction("同步收纳内容", self)
        refresh_action.triggered.connect(lambda checked=False: self.assistant.sync_desktop(show_message=True))

        manage_action = QAction("管理收纳盒内容", self)
        manage_action.triggered.connect(lambda checked=False: self.assistant.manage_box(self.box_index))

        view_action = QAction("切换为列表视图" if self.assistant.box_view_mode(self.box_index) == "grid" else "切换为图标视图", self)
        view_action.triggered.connect(lambda checked=False: self.assistant.toggle_box_view_mode(self.box_index))

        rename_action = QAction("重命名收纳盒", self)
        rename_action.triggered.connect(lambda checked=False: self.assistant.rename_box(self.box_index))

        dissolve_action = QAction("解散收纳盒", self)
        dissolve_action.triggered.connect(lambda checked=False: self.assistant.dissolve_box(self.box_index))
        dissolve_action.setEnabled(not self.assistant.layout_locked())

        save_layout_action = QAction("保存当前布局", self)
        save_layout_action.triggered.connect(lambda checked=False: self.assistant.save_layout(show_message=True))

        apply_layout_action = QAction("应用保存布局", self)
        apply_layout_action.triggered.connect(self.assistant.apply_saved_layout)

        menu.addAction(lock_action)
        menu.addAction(save_layout_action)
        menu.addAction(apply_layout_action)
        menu.addSeparator()
        menu.addAction(toggle_action)
        menu.addAction(manage_action)
        menu.addAction(refresh_action)
        menu.addAction(view_action)
        self.assistant.add_sort_actions(menu, self.box_index)
        menu.addAction(rename_action)
        menu.addSeparator()
        menu.addAction(dissolve_action)
        if global_pos is None:
            global_pos = self.menu_button.mapToGlobal(self.menu_button.rect().bottomLeft())
        menu.exec(global_pos)

    def contextMenuEvent(self, event):
        self.show_container_menu(event.globalPos())
        event.accept()

    def refresh_member_indices(self):
        self.member_indices = [
            index
            for index in self.member_indices
            if 0 <= index < len(self.assistant.config.get("boxes", []))
        ]
        if not self.member_indices:
            self.hide()
            return False
        if self.box_index not in self.member_indices:
            self.box_index = self.member_indices[0]
        self.container_key = box_model.group_key_for_indices(self.assistant.config, self.member_indices)
        return True

    def rebuild_tabs(self):
        while self.tab_layout.count():
            item = self.tab_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        boxes = self.assistant.config.get("boxes", [])
        for index in self.member_indices:
            if not 0 <= index < len(boxes):
                continue
            box = boxes[index]
            button = ContainerTabButton(box.get("name", "未命名"), index, self)
            button.setObjectName("activeContainerTabButton" if index == self.box_index else "containerTabButton")
            button.clicked.connect(lambda checked=False, i=index: self.set_active_box(i))
            self.tab_layout.addWidget(button, 1)

    def handle_tab_drag_finished(self, box_index, global_pos):
        if self.assistant.layout_locked():
            return

        if len(self.member_indices) < 2:
            return

        if self.tab_bar.geometry().contains(self.mapFromGlobal(global_pos)):
            return

        self.assistant.detach_container_tab(self, box_index, global_pos)

    def set_active_box(self, box_index):
        if box_index == self.box_index:
            return
        if box_index not in self.member_indices:
            return
        self.box_index = box_index
        self.refresh()

    def current_box(self):
        boxes = self.assistant.config.get("boxes", [])
        if not 0 <= self.box_index < len(boxes):
            return None
        return boxes[self.box_index]

    def title_color(self):
        box = self.current_box()
        color = box.get("title_color", "#111827") if box else "#111827"
        if not isinstance(color, str) or len(color) != 7 or not color.startswith("#"):
            return "#111827"
        return color

    def apply_title_color(self):
        color = self.title_color()
        self.title_label.setStyleSheet(f"color: {color}; font-size: 15px; font-weight: 800;")
        self.color_button.setStyleSheet(
            f"background-color: {color}; border: 1px solid rgba(17, 24, 39, 120); border-radius: 9px; padding: 0;"
        )

    def choose_title_color(self):
        box = self.current_box()
        if not box:
            return

        color, accepted = ask_color(self, "选择标题颜色", self.title_color())
        if not accepted:
            return

        box["title_color"] = color
        save_config(self.assistant.config)
        self.apply_title_color()
        if self.assistant.current_box_index == ALL_BOXES_VIEW_INDEX:
            self.assistant.show_box(ALL_BOXES_VIEW_INDEX)

    def refresh(self):
        if not self.refresh_member_indices():
            return

        self.clear_drag_target_button()
        boxes = self.assistant.config.get("boxes", [])
        if not 0 <= self.box_index < len(boxes):
            self.hide()
            return

        box = boxes[self.box_index]
        apps = box.get("apps", [])
        app_groups = box_model.app_display_groups(apps)
        box_name = box.get("name", "未命名")
        self.title_label.setText(box_name)
        self.count_label.setText(f"{len(app_groups)} 个")
        view_mode = self.assistant.box_view_mode(self.box_index)
        self.apply_title_color()
        self.rebuild_tabs()

        while self.app_grid.count():
            item = self.app_grid.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        if not apps:
            empty = QLabel("拖到这里归类")
            empty.setObjectName("containerCount")
            empty.setAlignment(Qt.AlignCenter)
            self.app_grid.addWidget(empty, 0, 0)
            return

        columns = 1 if view_mode == "list" else max(2, min(5, max(1, self.width() - 28) // 112))
        for display_index, group in enumerate(app_groups):
            app = group["app"]
            app_index = group["app_index"]
            display_name = app.get("name", "未命名")
            button = self.assistant.create_app_button(
                display_name,
                app.get("path", ""),
                self.box_index,
                app_index,
                view_mode,
            )
            button.setAcceptDrops(True)
            button.installEventFilter(self)
            if view_mode == "list":
                self.app_grid.addWidget(button, display_index, 0)
            else:
                self.app_grid.addWidget(button, display_index // columns, display_index % columns)

    def accepts_mime(self, mime_data):
        return mime_data.hasFormat(APP_MIME_TYPE) or mime_data.hasUrls()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.ContextMenu:
            if isinstance(watched, AppButton):
                self.assistant.show_app_menu(watched.box_index, watched.app_index, event.globalPos())
                return True
            self.show_container_menu(event.globalPos())
            return True

        if event.type() == QEvent.Type.Leave and not self.resizing and not self.dragging:
            self.unsetCursor()

        if event.type() == QEvent.Type.MouseMove:
            global_pos = event.globalPosition().toPoint()
            if self.resizing:
                self.resize_to_global_pos(global_pos)
                return True
            self.update_resize_cursor(global_pos)

        if event.type() == QEvent.Type.MouseButtonPress:
            if event.button() == Qt.RightButton:
                if isinstance(watched, AppButton):
                    self.assistant.show_app_menu(watched.box_index, watched.app_index, event.globalPosition().toPoint())
                else:
                    self.show_container_menu(event.globalPosition().toPoint())
                event.accept()
                return True

            if event.button() == Qt.LeftButton and self.begin_resize(event.globalPosition().toPoint()):
                event.accept()
                return True

        if event.type() == QEvent.Type.MouseButtonRelease:
            if self.resizing:
                self.finish_resize()
                event.accept()
                return True

        if event.type() in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
            if self.accepts_mime(event.mimeData()):
                self.set_drag_target_button(watched if isinstance(watched, AppButton) else None)
                event.acceptProposedAction()
                return True

        if event.type() == QEvent.Type.DragLeave:
            if watched in (self.app_container, self.scroll_area.viewport()) or watched is self.drag_target_button:
                self.clear_drag_target_button()
                return True

        if event.type() == QEvent.Type.Drop:
            if self.handle_drop_event(event, watched):
                return True

        return super().eventFilter(watched, event)

    def dragEnterEvent(self, event):
        if self.accepts_mime(event.mimeData()):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if self.accepts_mime(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.handle_drop_event(event, self)

    def drop_position_in_app_container(self, event, watched):
        position = event.position().toPoint()
        if watched is self.app_container:
            return position
        if isinstance(watched, QWidget):
            return watched.mapTo(self.app_container, position)
        return position

    def drop_target_app_index(self, event, watched):
        position = self.drop_position_in_app_container(event, watched)
        buttons = []
        for index in range(self.app_grid.count()):
            widget = self.app_grid.itemAt(index).widget()
            if isinstance(widget, AppButton) and widget.box_index == self.box_index:
                buttons.append(widget)

        buttons.sort(key=lambda button: button.app_index)
        for button in buttons:
            rect = button.geometry()
            if position.y() < rect.top():
                return button.app_index
            if rect.top() <= position.y() <= rect.bottom() and position.x() < rect.center().x():
                return button.app_index

        return len(buttons)

    def handle_drop_event(self, event, watched=None):
        mime_data = event.mimeData()
        if mime_data.hasFormat(APP_MIME_TYPE):
            self.clear_drag_target_button()
            data = bytes(mime_data.data(APP_MIME_TYPE)).decode("utf-8")
            try:
                source_box, source_app = [int(part) for part in data.split(":", 1)]
            except ValueError:
                return False

            target_app = self.drop_target_app_index(event, watched) if source_box == self.box_index else None
            self.assistant.move_app(source_box, source_app, self.box_index, target_app)
            event.acceptProposedAction()
            return True

        if mime_data.hasUrls():
            self.clear_drag_target_button()
            paths = [Path(url.toLocalFile()) for url in mime_data.urls() if url.isLocalFile()]
            if not paths:
                return False

            failed = self.assistant.add_external_paths_to_box(self.box_index, paths)
            if failed:
                show_warning(self, "收纳失败", "\n".join(failed[:8]))
            event.acceptProposedAction()
            return True

        return False

    def handle_internal_drop(self, event):
        data = bytes(event.mimeData().data(APP_MIME_TYPE)).decode("utf-8")
        try:
            source_box, source_app = [int(part) for part in data.split(":", 1)]
        except ValueError:
            return

        self.assistant.move_app(source_box, source_app, self.box_index)
        event.acceptProposedAction()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.begin_resize(event.globalPosition().toPoint()):
            event.accept()
            return

        if (
            event.button() == Qt.LeftButton
            and not self.assistant.layout_locked()
            and self.header.geometry().contains(event.position().toPoint())
        ):
            self.assistant.remember_state("调整收纳盒布局")
            self.dragging = True
            self.drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self.resizing:
            self.resize_to_global_pos(event.globalPosition().toPoint())
            event.accept()
            return

        if self.dragging and event.buttons() & Qt.LeftButton:
            target_position = event.globalPosition().toPoint() - self.drag_position
            self.move(self.assistant.snap_container_position(self, target_position))
            event.accept()

    def mouseReleaseEvent(self, event):
        if self.resizing:
            self.finish_resize()
            event.accept()
            return

        if self.dragging:
            self.dragging = False
            if not self.assistant.layout_locked() and self.assistant.maybe_merge_container(self):
                event.accept()
                return
            self.save_geometry()
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh()

    def closeEvent(self, event):
        if self.ready_to_save_geometry:
            self.save_geometry()
        event.accept()

    def hideEvent(self, event):
        if self.ready_to_save_geometry:
            self.save_geometry()
        super().hideEvent(event)
