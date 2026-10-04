from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from desktop_assistant.styles import SELECTION_PANEL_STYLE


class PopupDialog(QDialog):
    def __init__(self, title, message, buttons, parent=None):
        super().__init__(parent)
        self.chosen_value = None
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(360)
        self.setStyleSheet(SELECTION_PANEL_STYLE)

        layout = QVBoxLayout()
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(12)

        title_label = QLabel(title)
        title_label.setObjectName("selectionTitle")
        layout.addWidget(title_label)

        message_label = QLabel(message)
        message_label.setObjectName("selectionHint")
        message_label.setWordWrap(True)
        layout.addWidget(message_label)

        button_row = QHBoxLayout()
        button_row.addStretch()
        for text, value, primary in buttons:
            button = QPushButton(text)
            button.setObjectName("selectionPrimaryButton" if primary else "selectionSecondaryButton")
            button.clicked.connect(lambda checked=False, result=value: self.choose(result))
            button_row.addWidget(button)
        layout.addLayout(button_row)
        self.setLayout(layout)

    def choose(self, value):
        self.chosen_value = value
        self.accept()


class TextInputDialog(QDialog):
    def __init__(self, title, message, parent=None, default_text=""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(360)
        self.setStyleSheet(SELECTION_PANEL_STYLE)

        layout = QVBoxLayout()
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(12)

        title_label = QLabel(title)
        title_label.setObjectName("selectionTitle")
        layout.addWidget(title_label)

        message_label = QLabel(message)
        message_label.setObjectName("selectionHint")
        message_label.setWordWrap(True)
        layout.addWidget(message_label)

        self.input = QLineEdit()
        self.input.setObjectName("selectionInput")
        self.input.setText(default_text)
        self.input.selectAll()
        self.input.returnPressed.connect(self.accept)
        layout.addWidget(self.input)

        button_row = QHBoxLayout()
        button_row.addStretch()
        cancel_button = QPushButton("取消")
        cancel_button.setObjectName("selectionSecondaryButton")
        ok_button = QPushButton("确定")
        ok_button.setObjectName("selectionPrimaryButton")
        cancel_button.clicked.connect(self.reject)
        ok_button.clicked.connect(self.accept)
        button_row.addWidget(cancel_button)
        button_row.addWidget(ok_button)
        layout.addLayout(button_row)

        self.setLayout(layout)
        self.input.setFocus()

    def text_value(self):
        return self.input.text()


def show_info(parent, title, message):
    dialog = PopupDialog(title, message, [("确定", True, True)], parent)
    dialog.exec()


def show_warning(parent, title, message):
    dialog = PopupDialog(title, message, [("确定", True, True)], parent)
    dialog.exec()


def ask_confirmation(parent, title, message):
    dialog = PopupDialog(title, message, [("取消", False, False), ("确定", True, True)], parent)
    return dialog.exec() == QDialog.Accepted and bool(dialog.chosen_value)


def ask_text(parent, title, message, default_text=""):
    dialog = TextInputDialog(title, message, parent, default_text)
    if dialog.exec() != QDialog.Accepted:
        return "", False
    return dialog.text_value(), True
