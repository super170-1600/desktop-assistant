import sys
import traceback

from PySide6.QtWidgets import QApplication

from desktop_assistant.main_window import DesktopAssistant
from desktop_assistant.storage import ERROR_LOG_PATH


def main():
    if ERROR_LOG_PATH.exists():
        ERROR_LOG_PATH.unlink()

    app = QApplication(sys.argv)
    window = DesktopAssistant()
    window.show()
    window.raise_()
    window.activateWindow()
    sys.exit(app.exec())


def run():
    try:
        main()
    except Exception:
        with open(ERROR_LOG_PATH, "w", encoding="utf-8") as file:
            traceback.print_exc(file=file)
        raise
