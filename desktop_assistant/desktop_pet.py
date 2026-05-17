from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QVBoxLayout, QWidget

from desktop_assistant.storage import save_config
from desktop_assistant.styles import POPUP_MENU_STYLE


DEFAULT_PET_IMAGE_PATH = r"C:\Users\73161\Pictures\金舟图片压缩软件\c5808e7a-646e-4d09-b03c-404782baf665.jpg"


class PetImageWidget(QWidget):
    def __init__(self, image_path, size, parent=None):
        super().__init__(parent)
        self.image_path = image_path
        self.base_size = size
        self.pulse = 0
        self.pixmap = QPixmap(image_path) if image_path and Path(image_path).exists() else QPixmap()
        self.setFixedSize(size, size)

    def set_pulse(self, value):
        self.pulse = value
        self.update()

    def set_image_path(self, image_path):
        self.image_path = image_path
        self.pixmap = QPixmap(image_path) if image_path and Path(image_path).exists() else QPixmap()
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

        rect = self.rect().adjusted(4, 4 + self.pulse, -4, -4 + self.pulse)
        painter.setPen(QPen(QColor(255, 255, 255, 210), 2))
        painter.setBrush(QColor(255, 255, 255, 56))
        painter.drawRoundedRect(rect, 18, 18)

        if self.pixmap.isNull():
            painter.setPen(QPen(QColor(17, 24, 39, 220), 3))
            painter.drawEllipse(rect.adjusted(18, 18, -18, -18))
            painter.drawText(rect, Qt.AlignCenter, "桌宠")
            return

        image_rect = rect.adjusted(3, 3, -3, -3)
        path = QPainterPath()
        path.addRoundedRect(image_rect, 16, 16)
        painter.setClipPath(path)
        painter.drawPixmap(image_rect, self.pixmap)


class DesktopPet(QWidget):
    def __init__(self, assistant):
        super().__init__(None)
        self.assistant = assistant
        self.dragging = False
        self.drag_start_position = QPoint()
        self.window_start_position = QPoint()
        self.drag_moved = False
        self.pulse_state = 0

        pet_config = self.pet_config()
        image_path = pet_config.get("image_path") or DEFAULT_PET_IMAGE_PATH
        pet_config.setdefault("image_path", image_path)
        pet_config.setdefault("visible", True)
        pet_config.setdefault("size", 108)

        self.setWindowTitle("桌宠")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)

        self.bubble = QLabel()
        self.bubble.setObjectName("petBubble")
        self.bubble.setWordWrap(True)
        self.bubble.hide()

        self.image = PetImageWidget(image_path, int(pet_config.get("size", 108)), self)

        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.bubble)
        layout.addWidget(self.image, 0, Qt.AlignCenter)
        self.setLayout(layout)

        self.setStyleSheet(
            """
            QLabel#petBubble {
                background-color: rgba(255, 247, 251, 238);
                color: #111827;
                border: 1px solid rgba(245, 191, 210, 220);
                border-radius: 10px;
                padding: 7px 9px;
                font-size: 12px;
            }
            """
        )

        self.pulse_timer = QTimer(self)
        self.pulse_timer.setInterval(900)
        self.pulse_timer.timeout.connect(self.tick_pulse)
        self.pulse_timer.start()

        self.reminder_timer = QTimer(self)
        self.reminder_timer.setInterval(45000)
        self.reminder_timer.timeout.connect(self.show_task_hint)
        self.reminder_timer.start()

        self.restore_position()
        QTimer.singleShot(1200, self.show_task_hint)

    def pet_config(self):
        return self.assistant.config.setdefault("pet", {})

    def restore_position(self):
        cfg = self.pet_config()
        screen = QApplication.primaryScreen()
        if not screen:
            return

        geo = screen.availableGeometry()
        width = self.sizeHint().width()
        height = self.sizeHint().height()
        x = int(cfg.get("x", geo.right() - width - 30))
        y = int(cfg.get("y", geo.bottom() - height - 40))
        x = max(geo.left(), min(x, geo.right() - width))
        y = max(geo.top(), min(y, geo.bottom() - height))
        self.move(x, y)

    def save_position(self):
        cfg = self.pet_config()
        cfg["x"] = self.x()
        cfg["y"] = self.y()
        cfg["visible"] = self.isVisible()
        save_config(self.assistant.config)

    def tick_pulse(self):
        self.pulse_state = 1 - self.pulse_state
        self.image.set_pulse(self.pulse_state)

    def task_hint_text(self):
        tasks = self.assistant.today_tasks()
        total = len(tasks)
        done = sum(1 for task in tasks if task.get("done"))
        if total == 0:
            return "今天还没有任务。点我可以打开控制面板。"
        if done == total:
            return f"今日任务 {done}/{total}，已经完成啦。"
        return f"今日任务 {done}/{total}，还有 {total - done} 个待完成。"

    def show_message(self, text, timeout=3800):
        self.bubble.setText(text)
        self.bubble.show()
        self.adjustSize()
        QTimer.singleShot(timeout, self.hide_message)

    def hide_message(self):
        self.bubble.hide()
        self.adjustSize()

    def show_task_hint(self):
        if self.isVisible():
            self.show_message(self.task_hint_text())

    def toggle_assistant(self):
        if self.assistant.isVisible():
            self.assistant.hide()
            self.show_message("控制面板已收起。")
            return

        self.assistant.show()
        self.assistant.raise_()
        self.assistant.activateWindow()
        self.show_message("控制面板已打开。")

    def reset_position(self):
        self.pet_config().pop("x", None)
        self.pet_config().pop("y", None)
        self.restore_position()
        self.save_position()

    def show_pet_menu(self, global_pos):
        menu = QMenu(self)
        menu.setStyleSheet(POPUP_MENU_STYLE)

        panel_action = QAction("显示/隐藏控制面板", self)
        panel_action.triggered.connect(self.toggle_assistant)

        containers_action = QAction("显示/隐藏收纳盒", self)
        containers_action.triggered.connect(self.assistant.toggle_container_windows)

        task_action = QAction("今日任务提醒", self)
        task_action.triggered.connect(self.show_task_hint)

        reset_action = QAction("回到屏幕角落", self)
        reset_action.triggered.connect(self.reset_position)

        menu.addAction(panel_action)
        menu.addAction(containers_action)
        menu.addAction(task_action)
        menu.addSeparator()
        menu.addAction(reset_action)
        menu.exec(global_pos)

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self.show_pet_menu(event.globalPosition().toPoint())
            event.accept()
            return

        if event.button() == Qt.LeftButton:
            self.dragging = True
            self.drag_moved = False
            self.drag_start_position = event.globalPosition().toPoint()
            self.window_start_position = self.pos()
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.dragging and event.buttons() & Qt.LeftButton:
            delta = event.globalPosition().toPoint() - self.drag_start_position
            if delta.manhattanLength() >= QApplication.startDragDistance():
                self.drag_moved = True
            self.move(self.window_start_position + delta)
            event.accept()
            return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.dragging:
            self.dragging = False
            self.save_position()
            if not self.drag_moved:
                self.toggle_assistant()
            event.accept()
            return

        super().mouseReleaseEvent(event)

    def closeEvent(self, event):
        self.save_position()
        event.accept()
