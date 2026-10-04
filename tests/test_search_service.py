import unittest

from desktop_assistant.services.search_service import fuzzy_score, search_config_apps


class SearchServiceTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "boxes": [
                {
                    "name": "开发工具",
                    "apps": [
                        {"name": "Visual Studio Code", "path": "C:/Tools/Code.lnk"},
                        {"name": "项目资料", "path": "D:/Work/report.docx"},
                    ],
                },
                {
                    "name": "学习",
                    "apps": [
                        {"name": "课程报告", "path": "D:/School/report.docx"},
                    ],
                },
            ]
        }

    def test_search_matches_name_path_and_box(self):
        self.assertEqual(1, len(search_config_apps(self.config, "visual code")))
        self.assertEqual(2, len(search_config_apps(self.config, "report.docx")))
        self.assertEqual("课程报告", search_config_apps(self.config, "学习")[0]["app"]["name"])

    def test_search_requires_all_terms(self):
        results = search_config_apps(self.config, "开发 report")
        self.assertEqual(["项目资料"], [result["app"]["name"] for result in results])

    def test_empty_query_returns_no_results(self):
        self.assertEqual([], search_config_apps(self.config, "   "))

    def test_fuzzy_subsequence_matches(self):
        self.assertIsNotNone(fuzzy_score("Visual Studio Code", "vscode"))
        self.assertEqual(
            "Visual Studio Code",
            search_config_apps(self.config, "vscode")[0]["app"]["name"],
        )


if __name__ == "__main__":
    unittest.main()
