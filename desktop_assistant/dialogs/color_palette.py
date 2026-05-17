from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from desktop_assistant.styles import SELECTION_PANEL_STYLE


class ColorPaletteDialog(QDialog):
    COLORS = [
        "#111827", "#ef4444", "#f97316", "#f59e0b", "#22c55e", "#14b8a6",
        "#06b6d4", "#3b82f6", "#6366f1", "#8b5cf6", "#d946ef", "#ec4899",
        "#ffffff", "#f3f4f6", "#9ca3af", "#4b5563", "#1f2937", "#000000",
    ]

    def __init__(self, title, current_color="#111827", parent=None):
        super().__init__(parent)
        self.selected_color = current_color
        self.setWindowTitle(title)
        self.setModal(True)
        self.setStyleSheet(SELECTION_PANEL_STYLE)

        layout = QVBoxLayout()
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(12)

        title_label = QLabel(title)
        title_label.setObjectName("selectionTitle")
        layout.addWidget(title_label)

        palette = QGridLayout()
        palette.setSpacing(8)
        for index, color in enumerate(self.COLORS):
            button = QPushButton()
            button.setFixedSize(34, 28)
            button.setToolTip(color)
            button.setStyleSheet(
                f"background-color: {color}; border: 2px solid {'#ec4899' if color == current_color else '#f5bfd2'}; border-radius: 8px;"
            )
            button.clicked.connect(lambda checked=False, value=color: self.choose(value))
            palette.addWidget(button, index // 6, index % 6)
        layout.addLayout(palette)

        button_row = QHBoxLayout()
        button_row.addStretch()
        cancel_button = QPushButton("取消")
        cancel_button.setObjectName("selectionSecondaryButton")
        cancel_button.clicked.connect(self.reject)
        button_row.addWidget(cancel_button)
        layout.addLayout(button_row)

        self.setLayout(layout)

    def choose(self, color):
        self.selected_color = color
        self.accept()


def ask_color(parent, title, current_color):
    dialog = ColorPaletteDialog(title, current_color, parent)
    if dialog.exec() != QDialog.Accepted:
        return current_color, False
    return dialog.selected_color, True
