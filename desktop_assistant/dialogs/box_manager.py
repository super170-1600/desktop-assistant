from PySide6.QtCore import QFileInfo, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileIconProvider,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from desktop_assistant.styles import SELECTION_PANEL_STYLE


class BoxManagerDialog(QDialog):
    """Central list for Explorer-style operations on one collection box."""

    def __init__(self, assistant, box_index, parent=None):
        super().__init__(parent or assistant)
        self.assistant = assistant
        self.box_index = box_index
        self.icon_provider = QFileIconProvider()
        self.setModal(True)
        self.resize(760, 560)
        self.setStyleSheet(SELECTION_PANEL_STYLE)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(10)
        self.title_label = QLabel()
        self.title_label.setObjectName("selectionTitle")
        self.hint_label = QLabel("双击打开；也可以选择项目后进行定位、重命名、移出或删除。")
        self.hint_label.setObjectName("selectionHint")
        layout.addWidget(self.title_label)
        layout.addWidget(self.hint_label)

        self.list_widget = QListWidget()
        self.list_widget.setObjectName("selectionList")
        self.list_widget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_widget.itemDoubleClicked.connect(lambda _item: self.open_selected())
        self.list_widget.itemSelectionChanged.connect(self.update_actions)
        layout.addWidget(self.list_widget, 1)

        buttons = QHBoxLayout()
        self.open_button = self.add_button(buttons, "打开", self.open_selected, primary=True)
        self.reveal_button = self.add_button(buttons, "在资源管理器中显示", self.reveal_selected)
        self.rename_button = self.add_button(buttons, "重命名", self.rename_selected)
        self.move_button = self.add_button(buttons, "移出收纳盒", self.move_selected)
        self.delete_button = self.add_button(buttons, "删除到回收站", self.delete_selected)
        buttons.addStretch()
        self.add_button(buttons, "关闭", self.accept)
        layout.addLayout(buttons)
        self.refresh()

    def add_button(self, layout, text, callback, primary=False):
        button = QPushButton(text)
        button.setObjectName("selectionPrimaryButton" if primary else "selectionSecondaryButton")
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def current_index(self):
        item = self.list_widget.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def selected_indices(self):
        return sorted(
            {
                item.data(Qt.ItemDataRole.UserRole)
                for item in self.list_widget.selectedItems()
                if item.data(Qt.ItemDataRole.UserRole) is not None
            },
            reverse=True,
        )

    def refresh(self):
        boxes = self.assistant.config.get("boxes", [])
        if not 0 <= self.box_index < len(boxes):
            self.reject()
            return
        box = boxes[self.box_index]
        apps = box.get("apps", [])
        self.setWindowTitle(f"管理收纳盒 - {box.get('name', '未命名')}")
        self.title_label.setText(f"{box.get('name', '未命名')} · {len(apps)} 个项目")
        self.list_widget.clear()
        for index, app in enumerate(apps):
            path = str(app.get("path", ""))
            detail = self.assistant.app_detail_text(path)
            text = app.get("name", "未命名") + (f"\n{detail}" if detail else "")
            item = QListWidgetItem(self.icon_provider.icon(QFileInfo(path)), text)
            item.setData(Qt.ItemDataRole.UserRole, index)
            item.setToolTip(path)
            self.list_widget.addItem(item)
        self.update_actions()

    def update_actions(self):
        indices = self.selected_indices()
        index = self.current_index()
        app = self.assistant.app_at(self.box_index, index) if index is not None else None
        path = str(app.get("path", "")) if app else ""
        enabled = app is not None
        self.open_button.setEnabled(enabled)
        self.reveal_button.setEnabled(enabled and self.assistant.can_reveal_path(path))
        self.rename_button.setEnabled(len(indices) == 1 and self.assistant.can_reveal_path(path))
        self.move_button.setEnabled(bool(indices))
        self.delete_button.setEnabled(
            bool(indices)
            and all(
                self.assistant.can_reveal_path(
                    str((self.assistant.app_at(self.box_index, item_index) or {}).get("path", ""))
                )
                for item_index in indices
            )
        )

    def run_action(self, callback):
        index = self.current_index()
        if index is None:
            return
        callback(self.box_index, index)
        self.refresh()

    def run_selected_actions(self, callback):
        # Descending indices keep the remaining selections stable when an
        # operation removes entries from the box configuration.
        for index in self.selected_indices():
            callback(self.box_index, index)
        self.refresh()

    def open_selected(self):
        index = self.current_index()
        app = self.assistant.app_at(self.box_index, index) if index is not None else None
        if app:
            self.assistant.open_target(app.get("path", ""))

    def reveal_selected(self):
        index = self.current_index()
        app = self.assistant.app_at(self.box_index, index) if index is not None else None
        if app:
            self.assistant.open_containing_folder(app.get("path", ""))

    def rename_selected(self):
        self.run_action(self.assistant.rename_app_item)

    def move_selected(self):
        self.run_selected_actions(self.assistant.move_app_out_of_box)

    def delete_selected(self):
        self.run_selected_actions(self.assistant.recycle_app_item)
