from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QVBoxLayout, QWidget

from desktop_assistant import box_model
from desktop_assistant.constants import ALL_BOXES_VIEW_INDEX
from desktop_assistant.dialogs import ask_color, show_warning
from desktop_assistant.storage import save_config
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

        self.view_button = QPushButton("☷")
        self.view_button.setObjectName("containerToolButton")
        self.view_button.setFixedSize(20, 20)
        self.view_button.clicked.connect(self.toggle_view_mode)

        self.close_button = QPushButton("×")
        self.close_button.setObjectName("containerToolButton")
        self.close_button.setFixedSize(20, 20)
        self.close_button.setToolTip("解散这个收纳盒")
        self.close_button.clicked.connect(lambda checked=False: self.assistant.dissolve_box(self.box_index))

        header_layout.addWidget(self.title_label)
        header_layout.addWidget(self.color_button)
        header_layout.addWidget(self.count_label)
        header_layout.addStretch()
        header_layout.addWidget(self.min_button)
        header_layout.addWidget(self.view_button)
        header_layout.addWidget(self.menu_button)
        header_layout.addWidget(self.close_button)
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
                background-color: rgba(245, 245, 230, 38);
                border: 1px solid rgba(255, 255, 255, 170);
                border-radius: 0;
            }

            QWidget#containerHeader {
                background-color: rgba(255, 255, 255, 55);
                border-bottom: 1px solid rgba(255, 255, 255, 120);
                min-height: 30px;
                max-height: 30px;
            }

            QFrame#containerTabBar {
                background-color: rgba(255, 255, 255, 38);
                border-bottom: 1px solid rgba(255, 255, 255, 72);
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
                border-right: 1px solid rgba(255, 255, 255, 72);
                border-radius: 0;
                padding: 0 10px;
                font-size: 12px;
                min-height: 30px;
                max-height: 30px;
                min-width: 0;
            }

            QPushButton#activeContainerTabButton {
                background-color: rgba(255, 255, 255, 62);
                font-weight: 700;
            }

            QPushButton#containerTabButton:hover {
                background-color: rgba(255, 255, 255, 34);
            }

            QScrollArea#containerScrollArea {
                background: transparent;
                background-color: transparent;
                border: 0;
            }

            QScrollArea#containerScrollArea QScrollBar:vertical {
                background-color: rgba(255, 255, 255, 24);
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
                border-radius: 0;
                padding: 0;
                font-size: 14px;
            }

            QPushButton#containerToolButton:hover {
                background-color: rgba(255, 255, 255, 36);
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
                background: transparent;
                background-color: transparent;
                color: #111111;
                border: 0;
                border-radius: 0;
                font-size: 12px;
                padding: 4px;
                min-width: 82px;
                min-height: 78px;
                max-width: 96px;
                max-height: 86px;
            }

            QToolButton#appButton:hover {
                background-color: rgba(255, 255, 255, 28);
            }

            QToolButton#appRowButton {
                background: transparent;
                background-color: transparent;
                color: #111111;
                border: 0;
                border-radius: 6px;
                font-size: 12px;
                padding: 5px 6px;
                text-align: left;
                min-height: 40px;
            }

            QToolButton#appRowButton:hover {
                background-color: rgba(255, 255, 255, 34);
            }
            """
        )

    def restore_geometry(self):
        containers = self.assistant.config.setdefault("containers", {})
        cfg = containers.get(self.container_key, containers.get(str(self.box_index), {}))
        collapsed = bool(cfg.get("collapsed", False))
        if cfg:
            width = int(cfg.get("width", 360))
            height = int(cfg.get("height", 230))
            self.expanded_size = QSize(
                int(cfg.get("expanded_width", width)),
                int(cfg.get("expanded_height", height if not collapsed else 230)),
            )
            self.resize(width, height)
            self.move(int(cfg.get("x", 80)), int(cfg.get("y", 80)))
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
        cfg.update(
            {
                "x": self.x(),
                "y": self.y(),
                "width": self.width(),
                "height": self.height(),
                "collapsed": self.is_collapsed(),
                "expanded_width": self.expanded_size.width(),
                "expanded_height": self.expanded_size.height(),
            }
        )
        save_config(self.assistant.config)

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

    def show_container_menu(self, global_pos=None):
        menu = QMenu(self)
        menu.setStyleSheet(POPUP_MENU_STYLE)
        box = self.current_box()
        box_name = box.get("name", "未命名") if box else "未命名"

        toggle_action = QAction("显示里面的软件" if self.is_collapsed() else "隐藏里面的软件", self)
        toggle_action.triggered.connect(self.toggle_collapsed)

        refresh_action = QAction("同步收纳内容", self)
        refresh_action.triggered.connect(lambda checked=False: self.assistant.sync_desktop(show_message=True))

        view_action = QAction("切换为列表视图" if self.assistant.box_view_mode(self.box_index) == "grid" else "切换为图标视图", self)
        view_action.triggered.connect(lambda checked=False: self.assistant.toggle_box_view_mode(self.box_index))

        dissolve_action = QAction("解散收纳盒", self)
        dissolve_action.triggered.connect(lambda checked=False: self.assistant.dissolve_box(self.box_index))

        menu.addAction(toggle_action)
        menu.addAction(refresh_action)
        menu.addAction(view_action)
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

        boxes = self.assistant.config.get("boxes", [])
        if not 0 <= self.box_index < len(boxes):
            self.hide()
            return

        box = boxes[self.box_index]
        apps = box.get("apps", [])
        box_name = box.get("name", "未命名")
        self.title_label.setText(box_name)
        self.count_label.setText(f"{len(apps)} 个")
        self.close_button.setToolTip("解散这个收纳盒")
        view_mode = self.assistant.box_view_mode(self.box_index)
        self.view_button.setText("▦" if view_mode == "list" else "☷")
        self.view_button.setToolTip("切换为图标视图" if view_mode == "list" else "切换为列表视图")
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
        for app_index, app in enumerate(apps):
            button = self.assistant.create_app_button(
                app.get("name", "未命名"),
                app.get("path", ""),
                self.box_index,
                app_index,
                view_mode,
            )
            button.setAcceptDrops(True)
            button.installEventFilter(self)
            if view_mode == "list":
                self.app_grid.addWidget(button, app_index, 0)
            else:
                self.app_grid.addWidget(button, app_index // columns, app_index % columns)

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
                event.acceptProposedAction()
                return True

        if event.type() == QEvent.Type.Drop:
            if self.handle_drop_event(event):
                return True

        return super().eventFilter(watched, event)

    def dragEnterEvent(self, event):
        if self.accepts_mime(event.mimeData()):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if self.accepts_mime(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.handle_drop_event(event)

    def handle_drop_event(self, event):
        mime_data = event.mimeData()
        if mime_data.hasFormat(APP_MIME_TYPE):
            data = bytes(mime_data.data(APP_MIME_TYPE)).decode("utf-8")
            try:
                source_box, source_app = [int(part) for part in data.split(":", 1)]
            except ValueError:
                return False

            self.assistant.move_app(source_box, source_app, self.box_index)
            event.acceptProposedAction()
            return True

        if mime_data.hasUrls():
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

        if event.button() == Qt.LeftButton and self.header.geometry().contains(event.position().toPoint()):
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
            if self.assistant.maybe_merge_container(self):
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
