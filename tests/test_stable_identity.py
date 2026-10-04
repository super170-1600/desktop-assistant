import unittest

from desktop_assistant import box_model, storage
from desktop_assistant.main_window import DesktopAssistant
from desktop_assistant.services.layout_service import LayoutService


class ContainerSettingsHarness:
    shift_container_settings_after_removed = DesktopAssistant.shift_container_settings_after_removed

    def __init__(self, config):
        self.config = config
        self.layout_service = LayoutService(self.config)


class StableIdentityTests(unittest.TestCase):
    def test_legacy_numeric_and_name_layout_keys_migrate_to_box_ids(self):
        config = {
            "boxes": [
                {"id": "box-a", "name": "开发", "apps": []},
                {"id": "box-b", "name": "学习", "apps": []},
            ],
            "container_groups": [["开发", "学习"]],
            "containers": {
                "0": {"x": 10},
                "group:开发||学习": {"x": 20},
            },
        }

        normalized, changed = storage.normalize_config(config)

        self.assertTrue(changed)
        self.assertEqual([["box-a", "box-b"]], normalized["container_groups"])
        self.assertEqual({"box:box-a", "group:box-a||box-b"}, set(normalized["containers"]))

    def test_box_rename_does_not_change_container_identity(self):
        config = {
            "boxes": [
                {"id": "box-a", "name": "旧名称", "apps": []},
                {"id": "box-b", "name": "其他", "apps": []},
            ],
            "container_groups": [["box-a", "box-b"]],
        }
        before = box_model.group_key_for_indices(config, [0, 1])

        config["boxes"][0]["name"] = "新名称"
        after = box_model.group_key_for_indices(config, [0, 1])

        self.assertEqual("group:box-a||box-b", before)
        self.assertEqual(before, after)
        self.assertEqual([0, 1], box_model.group_indices_for_box(config, 0))

    def test_removing_box_rekeys_group_settings_without_shifting_other_boxes(self):
        config = {
            "boxes": [
                {"id": "box-b", "name": "B", "apps": []},
                {"id": "box-c", "name": "C", "apps": []},
            ],
            "container_groups": [["box-b", "box-c"]],
            "containers": {
                "box:box-a": {"x": 1},
                "box:box-c": {"x": 3},
                "group:box-a||box-b||box-c": {"x": 9},
            },
        }
        harness = ContainerSettingsHarness(config)

        harness.shift_container_settings_after_removed("box-a")

        self.assertNotIn("box:box-a", config["containers"])
        self.assertEqual({"x": 3}, config["containers"]["box:box-c"])
        self.assertEqual({"x": 9}, config["containers"]["group:box-b||box-c"])
        self.assertEqual([["box-b", "box-c"]], config["container_groups"])


if __name__ == "__main__":
    unittest.main()
