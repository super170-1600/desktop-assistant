from pathlib import Path

from PySide6.QtCore import QFileInfo, Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileIconProvider,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from desktop_assistant.services.folder_browser_service import format_file_size
from desktop_assistant.styles import SELECTION_PANEL_STYLE


class FolderBrowserDialog(QDialog):
    def __init__(self, folder, entries, truncated=False, parent=None):
        super().__init__(parent)
        self.folder = Path(folder)
        self.chosen_path = None
        self.open_in_explorer = False
        self.setWindowTitle(f"文件夹内容 - {self.folder.name}")
        self.setModal(True)
        self.resize(620, 480)
        self.setStyleSheet(SELECTION_PANEL_STYLE)

        layout = QVBoxLayout()
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(10)

        title = QLabel(self.folder.name or str(self.folder))
        title.setObjectName("selectionTitle")
        layout.addWidget(title)

        folder_count = sum(1 for entry in entries if entry["is_dir"])
        file_count = len(entries) - folder_count
        suffix = "，仅显示前 500 项" if truncated else ""
        hint = QLabel(f"{folder_count} 个文件夹，{file_count} 个文件{suffix}\n{self.folder}")
        hint.setObjectName("selectionHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.list_widget = QListWidget()
        self.list_widget.setObjectName("selectionList")
        self.list_widget.itemDoubleClicked.connect(self.open_item)
        icon_provider = QFileIconProvider()
        for entry in entries:
            detail = "文件夹" if entry["is_dir"] else format_file_size(entry["size"])
            text = f"{entry['name']}\n{detail}" if detail else entry["name"]
            item = QListWidgetItem(icon_provider.icon(QFileInfo(entry["path"])), text)
            item.setData(Qt.ItemDataRole.UserRole, entry["path"])
            item.setToolTip(entry["path"])
            self.list_widget.addItem(item)
        layout.addWidget(self.list_widget, 1)

        if not entries:
            empty = QListWidgetItem("这个文件夹是空的")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list_widget.addItem(empty)

        button_row = QHBoxLayout()
        open_folder_button = QPushButton("用资源管理器打开")
        open_folder_button.setObjectName("selectionSecondaryButton")
        open_folder_button.clicked.connect(self.choose_explorer)
        button_row.addWidget(open_folder_button)
        button_row.addStretch()

        close_button = QPushButton("关闭")
        close_button.setObjectName("selectionSecondaryButton")
        close_button.clicked.connect(self.reject)
        self.open_button = QPushButton("打开选中项")
        self.open_button.setObjectName("selectionPrimaryButton")
        self.open_button.clicked.connect(self.open_selected)
        self.open_button.setEnabled(bool(entries))
        self.list_widget.itemSelectionChanged.connect(
            lambda: self.open_button.setEnabled(self.list_widget.currentItem() is not None)
        )
        button_row.addWidget(close_button)
        button_row.addWidget(self.open_button)
        layout.addLayout(button_row)
        self.setLayout(layout)

    def open_item(self, item):
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            self.chosen_path = path
            self.accept()

    def open_selected(self):
        item = self.list_widget.currentItem()
        if item:
            self.open_item(item)

    def choose_explorer(self):
        self.open_in_explorer = True
        self.accept()
