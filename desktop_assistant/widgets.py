from pathlib import Path

from PySide6.QtCore import QMimeData, QPoint, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QCursor, QDrag
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QPushButton,
    QScrollBar,
    QSizePolicy,
    QStyle,
    QStyleOptionSlider,
    QToolButton,
)


APP_MIME_TYPE = "application/x-desktop-assistant-app"
TAB_MIME_TYPE = "application/x-desktop-assistant-tab"


class AppButton(QToolButton):
    def __init__(
        self,
        name,
        path,
        box_index,
        app_index,
        drag_finished=None,
        menu_requested=None,
        view_mode="grid",
        activated_requested=None,
    ):
        super().__init__()
        self.setText(name)
        self.path = path
        self.box_index = box_index
        self.app_index = app_index
        self.drag_finished = drag_finished
        self.menu_requested = menu_requested
        self.activated_requested = activated_requested
        self.drag_start_position = QPoint()
        self.view_mode = view_mode
        if view_mode == "list":
            self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            self.setIconSize(QSize(28, 28))
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.setMinimumHeight(42)
        else:
            self.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            self.setIconSize(QSize(40, 40))
        self.setAutoRaise(True)
        self.setProperty("dragTarget", False)

    def set_drag_target(self, active):
        if bool(self.property("dragTarget")) == active:
            return

        self.setProperty("dragTarget", active)
        if active:
            effect = QGraphicsDropShadowEffect(self)
            effect.setBlurRadius(22)
            effect.setOffset(0, 0)
            effect.setColor(QColor(80, 160, 255, 210))
            self.setGraphicsEffect(effect)
        else:
            self.setGraphicsEffect(None)

        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton and self.menu_requested:
            self.menu_requested(self.box_index, self.app_index, event.globalPosition().toPoint())
            event.accept()
            return

        if event.button() == Qt.LeftButton:
            self.drag_start_position = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not event.buttons() & Qt.LeftButton:
            return

        distance = (event.position().toPoint() - self.drag_start_position).manhattanLength()
        if distance < QApplication.startDragDistance():
            return

        mime_data = QMimeData()
        mime_data.setData(APP_MIME_TYPE, f"{self.box_index}:{self.app_index}".encode("utf-8"))
        mime_data.setText(self.text())
        path = Path(self.path)
        has_file_url = False
        if self.path and not str(self.path).casefold().startswith("shell:") and path.exists():
            mime_data.setUrls([QUrl.fromLocalFile(str(path))])
            has_file_url = True

        drag = QDrag(self)
        drag.setMimeData(mime_data)
        result = drag.exec(Qt.MoveAction | Qt.CopyAction, Qt.MoveAction)
        if result != Qt.IgnoreAction and has_file_url and not path.exists() and self.drag_finished:
            self.drag_finished(self.box_index, self.app_index)

    def contextMenuEvent(self, event):
        if self.menu_requested:
            self.menu_requested(self.box_index, self.app_index, event.globalPos())
            event.accept()
            return

        super().contextMenuEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton and self.activated_requested:
            self.activated_requested(self.box_index, self.app_index)
            event.accept()
            return

        super().mouseDoubleClickEvent(event)


class BoxButton(QPushButton):
    def __init__(self, assistant, box_index, text):
        super().__init__(text)
        self.assistant = assistant
        self.box_index = box_index
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(APP_MIME_TYPE):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat(APP_MIME_TYPE):
            event.acceptProposedAction()

    def dropEvent(self, event):
        data = bytes(event.mimeData().data(APP_MIME_TYPE)).decode("utf-8")
        try:
            source_box, source_app = [int(part) for part in data.split(":", 1)]
        except ValueError:
            return

        self.assistant.move_app(source_box, source_app, self.box_index)
        event.acceptProposedAction()


class ContainerTabButton(QPushButton):
    def __init__(self, name, box_index, container):
        super().__init__(name)
        self.box_index = box_index
        self.container = container
        self.drag_start_position = QPoint()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_start_position = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not event.buttons() & Qt.LeftButton:
            return

        distance = (event.position().toPoint() - self.drag_start_position).manhattanLength()
        if distance < QApplication.startDragDistance():
            return

        mime_data = QMimeData()
        mime_data.setData(TAB_MIME_TYPE, str(self.box_index).encode("utf-8"))
        mime_data.setText(self.text())

        drag = QDrag(self)
        drag.setMimeData(mime_data)
        drag.exec(Qt.MoveAction)
        cursor_pos = QCursor.pos()
        self.container.handle_tab_drag_finished(self.box_index, cursor_pos)


class DragScrollBar(QScrollBar):
    def __init__(self, orientation=Qt.Vertical, parent=None):
        super().__init__(orientation, parent)
        self.dragging_slider = False
        self.drag_offset = 0
        self.setSingleStep(24)

    def slider_rect(self):
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        return self.style().subControlRect(
            QStyle.ComplexControl.CC_ScrollBar,
            option,
            QStyle.SubControl.SC_ScrollBarSlider,
            self,
        )

    def groove_rect(self):
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        return self.style().subControlRect(
            QStyle.ComplexControl.CC_ScrollBar,
            option,
            QStyle.SubControl.SC_ScrollBarGroove,
            self,
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            position = event.position().toPoint()
            slider = self.slider_rect()
            self.dragging_slider = True
            if self.orientation() == Qt.Vertical:
                self.drag_offset = position.y() - slider.top() if slider.contains(position) else slider.height() // 2
            else:
                self.drag_offset = position.x() - slider.left() if slider.contains(position) else slider.width() // 2
            self.set_value_from_position(position)
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.dragging_slider and event.buttons() & Qt.LeftButton:
            self.set_value_from_position(event.position().toPoint())
            event.accept()
            return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.dragging_slider and event.button() == Qt.LeftButton:
            self.dragging_slider = False
            event.accept()
            return

        super().mouseReleaseEvent(event)

    def set_value_from_position(self, position):
        groove = self.groove_rect()
        slider = self.slider_rect()
        if self.orientation() == Qt.Vertical:
            span = max(1, groove.height() - slider.height())
            slider_position = position.y() - self.drag_offset - groove.top()
        else:
            span = max(1, groove.width() - slider.width())
            slider_position = position.x() - self.drag_offset - groove.left()

        slider_position = max(0, min(span, slider_position))
        value = QStyle.sliderValueFromPosition(
            self.minimum(),
            self.maximum(),
            slider_position,
            span,
            self.invertedAppearance(),
        )
        self.setValue(value)
