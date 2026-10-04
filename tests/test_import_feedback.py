import unittest
from unittest.mock import MagicMock, patch

from desktop_assistant.main_window import DesktopAssistant


class ImportFeedbackTests(unittest.TestCase):
    def test_mixed_failure_and_reference_explains_both(self):
        window = MagicMock()
        window.config = {"boxes": [{"name": "test", "apps": []}]}
        entries = [{"name": "project", "path": "C:/project", "kind": "reference",
                    "reference_reason": "包含桌面助手自身文件"}]
        with (
            patch("desktop_assistant.main_window.save_config"),
            patch("desktop_assistant.main_window.show_warning") as warning,
        ):
            DesktopAssistant.finish_external_paths_import(window, 0, entries, ["locked: file in use"])
        message = warning.call_args.args[2]
        self.assertIn("仅引用 1 个", message)
        self.assertIn("已移入 0 个", message)
        self.assertIn("包含桌面助手自身文件", message)
        self.assertIn("locked: file in use", message)
        self.assertIn("桌面图标仍保留", message)

