from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from desktop_assistant.dialogs.base import show_info
from desktop_assistant.styles import SELECTION_PANEL_STYLE


class ShortcutSelectionDialog(QDialog):
    def __init__(self, title, message, shortcuts, action_text, parent=None, category_names=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.resize(460, 420)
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

        self.category_combo = None
        if category_names:
            category_row = QHBoxLayout()
            category_label = QLabel("目标分类")
            self.category_combo = QComboBox()
            self.category_combo.setObjectName("selectionCombo")
            self.category_combo.addItems(category_names)
            category_row.addWidget(category_label)
            category_row.addWidget(self.category_combo, 1)
            layout.addLayout(category_row)

        self.shortcut_list = QListWidget()
        self.shortcut_list.setObjectName("selectionList")
        for shortcut in shortcuts:
            item = QListWidgetItem(shortcut.name)
            item.setToolTip(str(shortcut))
            item.setData(Qt.UserRole, str(shortcut))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.shortcut_list.addItem(item)
        layout.addWidget(self.shortcut_list, 1)

        selection_layout = QHBoxLayout()
        select_all_button = QPushButton("全选")
        select_none_button = QPushButton("全不选")
        select_all_button.setObjectName("selectionSecondaryButton")
        select_none_button.setObjectName("selectionSecondaryButton")
        select_all_button.clicked.connect(lambda: self.set_all_checked(True))
        select_none_button.clicked.connect(lambda: self.set_all_checked(False))
        selection_layout.addWidget(select_all_button)
        selection_layout.addWidget(select_none_button)
        selection_layout.addStretch()
        layout.addLayout(selection_layout)

        button_layout = QHBoxLayout()
        button_layout.addStretch()
        action_button = QPushButton(action_text)
        cancel_button = QPushButton("取消")
        action_button.setObjectName("selectionPrimaryButton")
        cancel_button.setObjectName("selectionSecondaryButton")
        action_button.clicked.connect(self.accept_selected)
        cancel_button.clicked.connect(self.reject)
        button_layout.addWidget(action_button)
        button_layout.addWidget(cancel_button)
        layout.addLayout(button_layout)

        self.setLayout(layout)

    def set_all_checked(self, checked):
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for index in range(self.shortcut_list.count()):
            self.shortcut_list.item(index).setCheckState(state)

    def selected_shortcuts(self):
        selected = []
        for index in range(self.shortcut_list.count()):
            item = self.shortcut_list.item(index)
            if item.checkState() == Qt.CheckState.Checked:
                selected.append(Path(item.data(Qt.UserRole)))
        return selected

    def selected_category_index(self):
        if not self.category_combo:
            return 0
        return self.category_combo.currentIndex()

    def accept_selected(self):
        if not self.selected_shortcuts():
            show_info(self, "请选择", "至少选择一个快捷方式。")
            return
        self.accept()
