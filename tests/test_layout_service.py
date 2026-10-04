import unittest
from datetime import datetime

from PySide6.QtCore import QRect

from desktop_assistant.services.layout_service import (
    LayoutService,
    clamped_rect,
    first_free_rect,
    rect_overlaps,
    screen_rect_for_window_rect,
)


class LayoutServiceTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "boxes": [{"id": "box-a", "name": "项目", "apps": [{"path": "C:/safe.txt"}]}],
            "window": {"width": 640},
            "control_panel": {"collapsed": False},
            "containers": {"box:box-a": {"x": 10}},
            "container_groups": [],
            "layout_locked": True,
        }
        self.service = LayoutService(
            self.config,
            now_provider=lambda: datetime(2026, 6, 15, 10, 30, 45),
        )

    def test_snapshot_contains_only_layout_state_and_is_detached(self):
        snapshot = self.service.create_snapshot("", layout_locked=True)

        self.assertEqual("布局 2026-06-15 10:30:45", snapshot["name"])
        self.assertNotIn("boxes", snapshot)
        snapshot["containers"]["box:box-a"]["x"] = 99
        self.assertEqual(10, self.config["containers"]["box:box-a"]["x"])

    def test_internal_and_named_snapshots_have_separate_lifecycle(self):
        internal = self.service.create_snapshot("自动")
        self.service.save_snapshot(internal, add_to_history=False)
        self.assertTrue(self.config["saved_layout"]["internal"])
        self.assertEqual([], self.service.saved_choices())

        named = self.service.create_snapshot("工作")
        self.service.save_snapshot(named, add_to_history=True)
        self.assertEqual(["工作"], [item["name"] for item in self.service.saved_choices()])

    def test_history_is_trimmed_and_layout_can_be_deleted(self):
        self.config["saved_layouts"] = [{"name": str(index)} for index in range(4)]
        self.service.trim_history(limit=2)
        self.assertEqual(["2", "3"], [item["name"] for item in self.config["saved_layouts"]])

        self.assertTrue(self.service.delete_snapshot({"name": "2"}))
        self.assertEqual(["3"], [item["name"] for item in self.config["saved_layouts"]])

    def test_recovery_snapshots_are_deduplicated_and_rolling(self):
        first = self.service.create_snapshot("自动备份")
        self.assertTrue(self.service.save_recovery_snapshot(first, limit=2))
        self.assertFalse(self.service.save_recovery_snapshot(first, limit=2))

        self.config["window"]["width"] = 700
        second = self.service.create_snapshot("自动备份")
        self.assertTrue(self.service.save_recovery_snapshot(second, limit=2))
        self.config["window"]["width"] = 800
        third = self.service.create_snapshot("自动备份")
        self.assertTrue(self.service.save_recovery_snapshot(third, limit=2))

        self.assertEqual([800, 700], [item["window"]["width"] for item in self.service.recovery_choices()])

    def test_recovery_snapshot_matches_display_environment(self):
        laptop = [{"width": 1920, "height": 1080, "x": 0, "y": 0, "scale": 1.0}]
        docked = [
            {"width": 1920, "height": 1080, "x": 0, "y": 0, "scale": 1.0},
            {"width": 2560, "height": 1440, "x": 1920, "y": 0, "scale": 1.25},
        ]
        self.service.save_recovery_snapshot(
            self.service.create_snapshot("笔记本", display_environment=laptop)
        )
        self.config["window"]["width"] = 900
        self.service.save_recovery_snapshot(
            self.service.create_snapshot("扩展屏", display_environment=docked)
        )

        self.assertEqual(
            "笔记本",
            self.service.best_recovery_for_environment(laptop)["name"],
        )

    def test_apply_snapshot_never_replaces_file_index(self):
        boxes = self.config["boxes"]
        changed = self.service.apply_snapshot(
            {
                "boxes": [{"name": "危险覆盖", "apps": []}],
                "window": {"width": 900},
                "layout_locked": False,
            }
        )

        self.assertTrue(changed)
        self.assertIs(boxes, self.config["boxes"])
        self.assertEqual(900, self.config["window"]["width"])
        self.assertFalse(self.config["layout_locked"])

    def test_removing_identity_rekeys_container_settings(self):
        self.config["boxes"] = [
            {"id": "box-b", "name": "B", "apps": []},
            {"id": "box-c", "name": "C", "apps": []},
        ]
        self.config["container_groups"] = [["box-b", "box-c"]]
        self.config["containers"] = {
            "box:box-a": {"x": 1},
            "group:box-a||box-b||box-c": {"x": 2},
        }

        self.service.remove_container_identity("box-a")

        self.assertEqual({"group:box-b||box-c": {"x": 2}}, self.config["containers"])


class LayoutGeometryTests(unittest.TestCase):
    def test_screen_selection_prefers_largest_intersection(self):
        left = QRect(0, 0, 100, 100)
        right = QRect(100, 0, 100, 100)

        selected = screen_rect_for_window_rect(QRect(80, 10, 80, 60), [left, right], left)

        self.assertEqual(right, selected)

    def test_offscreen_window_falls_back_to_primary(self):
        primary = QRect(0, 0, 100, 100)
        secondary = QRect(100, 0, 100, 100)

        selected = screen_rect_for_window_rect(QRect(500, 500, 40, 40), [secondary], primary)

        self.assertEqual(primary, selected)

    def test_clamp_and_free_position_keep_container_visible(self):
        screen = QRect(0, 0, 300, 200)
        clamped = clamped_rect(QRect(280, 190, 120, 90), screen, 80, 60)
        self.assertEqual(QRect(180, 110, 120, 90), clamped)

        occupied = [QRect(12, 12, 120, 90)]
        free = first_free_rect(QRect(12, 12, 120, 90), screen, occupied, 80, 60)
        self.assertFalse(rect_overlaps(free, occupied))
        self.assertTrue(screen.contains(free))


if __name__ == "__main__":
    unittest.main()
