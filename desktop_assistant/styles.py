SELECTION_PANEL_STYLE = """
QDialog {
    background-color: #fff7fb;
    color: #111827;
}

QLabel {
    color: #111827;
    font-size: 13px;
}

QLabel#selectionTitle {
    color: #111827;
    font-size: 17px;
    font-weight: 700;
}

QLabel#selectionHint {
    color: #374151;
    font-size: 12px;
    line-height: 1.4;
}

QFrame#selectionCard,
QListWidget#selectionList {
    background-color: #ffffff;
    color: #111827;
    border: 1px solid #f5bfd2;
    border-radius: 12px;
}

QFrame#selectionCard {
    border-radius: 14px;
}

QLabel#selectionCardTitle {
    color: #831843;
    font-size: 12px;
    font-weight: 700;
}

QLabel#selectionNames {
    color: #111827;
    font-size: 13px;
    font-weight: 600;
}

QListWidget#selectionList {
    padding: 6px;
}

QListWidget#selectionList::item {
    color: #111827;
    padding: 7px;
    border-radius: 8px;
}

QListWidget#selectionList::item:hover {
    background-color: #fff1f6;
}

QListWidget#selectionList::item:selected {
    background-color: #fce7f3;
}

QComboBox#selectionCombo {
    background-color: #ffffff;
    color: #111827;
    border: 1px solid #f5bfd2;
    border-radius: 10px;
    padding: 6px;
}

QLineEdit#selectionInput {
    background-color: #ffffff;
    color: #111827;
    border: 1px solid #f5bfd2;
    border-radius: 10px;
    padding: 8px 10px;
    font-size: 13px;
}

QProgressBar#selectionProgress {
    background-color: #ffffff;
    color: #111827;
    border: 1px solid #f5bfd2;
    border-radius: 10px;
    height: 18px;
    text-align: center;
}

QProgressBar#selectionProgress::chunk {
    background-color: #f9a8d4;
    border-radius: 9px;
}

QPushButton {
    color: #111827;
    background-color: #ffffff;
    border: 1px solid #f0abc2;
    border-radius: 12px;
    padding: 8px 14px;
    font-size: 13px;
}

QPushButton#selectionSecondaryButton {
    background-color: #ffffff;
    border: 1px solid #f0abc2;
}

QPushButton#selectionSecondaryButton:hover {
    background-color: #fff1f6;
    border-color: #ec4899;
}

QPushButton#selectionPrimaryButton {
    background-color: #f9a8d4;
    border: 1px solid #ec4899;
    font-weight: 700;
}

QPushButton#selectionPrimaryButton:hover {
    background-color: #f472b6;
}
"""

POPUP_MENU_STYLE = """
QMenu {
    background-color: #fff7fb;
    color: #111827;
    border: 1px solid #f5bfd2;
    border-radius: 10px;
    padding: 6px;
}

QMenu::item {
    padding: 7px 28px 7px 12px;
    border-radius: 7px;
}

QMenu::item:selected {
    background-color: #fce7f3;
}

QMenu::item:disabled {
    color: #9ca3af;
}

QMenu::separator {
    height: 1px;
    background-color: #f5bfd2;
    margin: 6px 4px;
}
"""
