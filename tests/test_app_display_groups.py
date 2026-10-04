import unittest

from desktop_assistant.box_model import app_display_groups


class AppDisplayGroupTests(unittest.TestCase):
    def test_same_named_shortcuts_are_folded_case_insensitively(self):
        apps = [
            {"name": "WeChat", "path": "C:/Users/me/Desktop/WeChat.lnk"},
            {"name": "wechat", "path": "C:/Users/Public/Desktop/WeChat.lnk"},
            {"name": "Notes", "path": "C:/Users/me/Desktop/Notes.url"},
        ]

        groups = app_display_groups(apps)

        self.assertEqual(2, len(groups))
        self.assertEqual([0, 1], groups[0]["indices"])
        self.assertEqual(0, groups[0]["app_index"])

    def test_same_named_regular_files_remain_separate(self):
        apps = [
            {"name": "report", "path": "D:/Work/report.docx"},
            {"name": "report", "path": "D:/School/report.docx"},
        ]

        groups = app_display_groups(apps)

        self.assertEqual(2, len(groups))

    def test_exact_duplicate_regular_paths_are_folded(self):
        apps = [
            {"name": "report", "path": "D:/Work/report.docx"},
            {"name": "renamed report", "path": "d:/work/REPORT.docx"},
        ]

        groups = app_display_groups(apps)

        self.assertEqual(1, len(groups))
        self.assertEqual([0, 1], groups[0]["indices"])


if __name__ == "__main__":
    unittest.main()
