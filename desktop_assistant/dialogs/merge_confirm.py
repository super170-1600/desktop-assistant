from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from desktop_assistant.styles import SELECTION_PANEL_STYLE


class MergeConfirmDialog(QDialog):
    def __init__(self, source_names, target_names, parent=None):
        super().__init__(parent)
        self.setWindowTitle("融合收纳盒")
        self.setModal(True)
        self.resize(420, 260)
        self.setStyleSheet(SELECTION_PANEL_STYLE)

        layout = QVBoxLayout()
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(12)

        title = QLabel("要把它们融合成一个收纳盒吗？")
        title.setObjectName("selectionTitle")
        layout.addWidget(title)

        hint = QLabel("融合后会共用一个浮动窗口，顶部用标签切换。原来的分类和里面的软件都不会被删除。")
        hint.setObjectName("selectionHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        cards.addWidget(self.name_card("移动过来的", source_names))
        cards.addWidget(self.name_card("准备融合到", target_names))
        layout.addLayout(cards)

        button_row = QHBoxLayout()
        button_row.addStretch()
        cancel_button = QPushButton("先不融合")
        cancel_button.setObjectName("selectionSecondaryButton")
        accept_button = QPushButton("融合成标签页")
        accept_button.setObjectName("selectionPrimaryButton")
        cancel_button.clicked.connect(self.reject)
        accept_button.clicked.connect(self.accept)
        button_row.addWidget(cancel_button)
        button_row.addWidget(accept_button)
        layout.addLayout(button_row)

        self.setLayout(layout)

    def name_card(self, title, names):
        card = QFrame()
        card.setObjectName("selectionCard")
        card_layout = QVBoxLayout()
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(6)

        title_label = QLabel(title)
        title_label.setObjectName("selectionCardTitle")
        names_label = QLabel("、".join(names) if names else "未命名")
        names_label.setObjectName("selectionNames")
        names_label.setWordWrap(True)

        card_layout.addWidget(title_label)
        card_layout.addWidget(names_label, 1)
        card.setLayout(card_layout)
        return card
