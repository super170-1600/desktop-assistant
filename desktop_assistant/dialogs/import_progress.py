from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from desktop_assistant.styles import SELECTION_PANEL_STYLE


class ImportProgressDialog(QDialog):
    cancel_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cancelling = False
        self.allow_closing = False

        self.setWindowTitle("后台收纳")
        self.setModal(False)
        self.setMinimumWidth(420)
        self.setStyleSheet(SELECTION_PANEL_STYLE)

        layout = QVBoxLayout()
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(12)

        title_label = QLabel("正在后台收纳")
        title_label.setObjectName("selectionTitle")
        layout.addWidget(title_label)

        self.message_label = QLabel("正在准备...")
        self.message_label.setObjectName("selectionHint")
        self.message_label.setWordWrap(True)
        layout.addWidget(self.message_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("selectionProgress")
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)

        button_row = QHBoxLayout()
        button_row.addStretch()
        self.cancel_button = QPushButton("取消")
        self.cancel_button.setObjectName("selectionSecondaryButton")
        self.cancel_button.clicked.connect(self.request_cancel)
        button_row.addWidget(self.cancel_button)
        layout.addLayout(button_row)

        self.setLayout(layout)

    def set_progress(self, current, total, message):
        if total <= 0:
            self.progress_bar.setRange(0, 0)
        else:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(max(0, min(current, total)))

        if message:
            self.message_label.setText(message)

    def request_cancel(self):
        if self.cancelling:
            return

        self.cancelling = True
        self.cancel_button.setEnabled(False)
        self.cancel_button.setText("正在取消")
        self.progress_bar.setRange(0, 0)
        self.message_label.setText("正在取消后台收纳，已经完成的项目会保留...")
        self.cancel_requested.emit()

    def finish_and_close(self):
        self.allow_closing = True
        self.accept()

    def reject(self):
        self.request_cancel()

    def closeEvent(self, event):
        if self.allow_closing:
            event.accept()
            return

        self.request_cancel()
        event.ignore()
