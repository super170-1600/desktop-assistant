from copy import deepcopy
from datetime import datetime

from PySide6.QtCore import QRect

from desktop_assistant import box_model
from desktop_assistant.storage import LAYOUT_FIELDS


class LayoutService:
    def __init__(self, config, now_provider=None):
        self.config = config
        self.now_provider = now_provider or datetime.now

    def create_snapshot(self, layout_name="", layout_locked=False, display_environment=None):
        created_at = self.now_provider().strftime("%Y-%m-%d %H:%M:%S")
        snapshot = {
            "name": layout_name.strip() or f"布局 {created_at}",
            "created_at": created_at,
            "window": deepcopy(self.config.get("window", {})),
            "control_panel": deepcopy(self.config.get("control_panel", {})),
            "containers": deepcopy(self.config.get("containers", {})),
            "container_groups": deepcopy(self.config.get("container_groups", [])),
            "layout_locked": bool(layout_locked),
        }
        if isinstance(display_environment, list):
            snapshot["display_environment"] = deepcopy(display_environment)
        return snapshot

    def save_snapshot(self, snapshot, add_to_history=False, history_limit=20):
        self.config["saved_layout"] = deepcopy(snapshot)
        if add_to_history:
            self.config.setdefault("saved_layouts", []).append(deepcopy(snapshot))
            self.trim_history(history_limit)
        else:
            self.config["saved_layout"]["internal"] = True

    def save_recovery_snapshot(self, snapshot, limit=5):
        recovery_snapshots = self.config.setdefault("layout_recovery_snapshots", [])
        comparable = {
            **{key: snapshot.get(key) for key in LAYOUT_FIELDS},
            "display_environment": snapshot.get("display_environment"),
        }
        if recovery_snapshots:
            latest = recovery_snapshots[-1]
            latest_comparable = {
                **{key: latest.get(key) for key in LAYOUT_FIELDS},
                "display_environment": latest.get("display_environment"),
            }
            if comparable == latest_comparable:
                return False

        recovery_snapshots.append(deepcopy(snapshot))
        if len(recovery_snapshots) > limit:
            self.config["layout_recovery_snapshots"] = recovery_snapshots[-limit:]
        return True

    def recovery_choices(self):
        return [
            snapshot
            for snapshot in reversed(self.config.get("layout_recovery_snapshots", []))
            if isinstance(snapshot, dict)
        ]

    def best_recovery_for_environment(self, display_environment):
        if not isinstance(display_environment, list):
            return None
        return next(
            (
                snapshot
                for snapshot in self.recovery_choices()
                if snapshot.get("display_environment") == display_environment
            ),
            None,
        )

    def saved_choices(self):
        layouts = [
            layout
            for layout in self.config.get("saved_layouts", [])
            if isinstance(layout, dict)
        ]
        legacy_layout = self.config.get("saved_layout")
        if isinstance(legacy_layout, dict) and not legacy_layout.get("internal") and legacy_layout not in layouts:
            legacy_layout = deepcopy(legacy_layout)
            legacy_layout.setdefault("name", "上次保存的布局")
            legacy_layout.setdefault("created_at", "")
            layouts.insert(0, legacy_layout)
        return layouts

    def trim_history(self, limit=20):
        layouts = self.config.get("saved_layouts", [])
        if isinstance(layouts, list) and len(layouts) > limit:
            self.config["saved_layouts"] = layouts[-limit:]

    def delete_snapshot(self, layout):
        layouts = self.config.get("saved_layouts", [])
        removed_from_history = False
        removed_legacy = False
        if isinstance(layouts, list):
            kept_layouts = [item for item in layouts if item != layout]
            removed_from_history = len(kept_layouts) != len(layouts)
            self.config["saved_layouts"] = kept_layouts

        legacy_layout = self.config.get("saved_layout")
        if isinstance(legacy_layout, dict) and not legacy_layout.get("internal"):
            same_layout = legacy_layout == layout or (
                not removed_from_history
                and layout.get("name", "上次保存的布局")
                == legacy_layout.get("name", "上次保存的布局")
                and layout.get("created_at", "") == legacy_layout.get("created_at", "")
            )
            if same_layout:
                self.config.pop("saved_layout", None)
                removed_legacy = True

        return removed_from_history or removed_legacy

    def apply_snapshot(self, saved_layout):
        changed = False
        for key in LAYOUT_FIELDS:
            if key not in saved_layout:
                continue
            value = deepcopy(saved_layout[key])
            if self.config.get(key) != value:
                self.config[key] = value
                changed = True
        return changed

    def remove_container_identity(self, removed_identity):
        old_settings = self.config.get("containers", {})
        new_settings = {}

        for key, value in old_settings.items():
            if key == f"{box_model.BOX_PREFIX}{removed_identity}":
                continue
            if not key.startswith(box_model.GROUP_PREFIX):
                new_settings[key] = value
                continue

            identities = key.removeprefix(box_model.GROUP_PREFIX).split(box_model.GROUP_SEPARATOR)
            identities = [identity for identity in identities if identity != removed_identity]
            if not identities:
                continue
            new_key = (
                f"{box_model.BOX_PREFIX}{identities[0]}"
                if len(identities) == 1
                else box_model.group_key_for_identities(identities)
            )
            new_settings[new_key] = value

        self.config["containers"] = new_settings
        box_model.normalize_container_groups(self.config)


def screen_rect_for_window_rect(window_rect, screen_rects, primary_rect=None):
    if not screen_rects:
        return primary_rect or QRect(0, 0, 1280, 720)

    best_rect = screen_rects[0]
    best_area = -1
    for screen_rect in screen_rects:
        intersection = window_rect.intersected(screen_rect)
        area = intersection.width() * intersection.height()
        if area > best_area:
            best_area = area
            best_rect = screen_rect

    return primary_rect or best_rect if best_area <= 0 else best_rect


def clamped_rect(rect, screen_rect, min_width, min_height):
    width = min(max(rect.width(), min_width), max(min_width, screen_rect.width()))
    height = min(max(rect.height(), min_height), max(min_height, screen_rect.height()))
    x = max(screen_rect.left(), min(rect.x(), screen_rect.right() - width + 1))
    y = max(screen_rect.top(), min(rect.y(), screen_rect.bottom() - height + 1))
    return QRect(x, y, width, height)


def rect_overlaps(rect, placed_rects, minimum_area=1200):
    return any(
        rect.intersected(other).width() * rect.intersected(other).height() >= minimum_area
        for other in placed_rects
    )


def first_free_rect(rect, screen_rect, placed_rects, min_width, min_height, gap=12):
    target = clamped_rect(rect, screen_rect, min_width, min_height)
    width = target.width()
    height = target.height()
    step_x = min(width + gap, max(1, screen_rect.width()))
    step_y = min(height + gap, max(1, screen_rect.height()))

    y = screen_rect.top() + gap
    max_y = max(screen_rect.top(), screen_rect.bottom() - height + 1)
    while y <= max_y:
        x = screen_rect.left() + gap
        max_x = max(screen_rect.left(), screen_rect.right() - width + 1)
        while x <= max_x:
            candidate = QRect(x, y, width, height)
            if not rect_overlaps(candidate, placed_rects):
                return candidate
            x += step_x
        y += step_y

    offset = min(28 * len(placed_rects), 180)
    return QRect(
        min(screen_rect.left() + gap + offset, max(screen_rect.left(), screen_rect.right() - width + 1)),
        min(screen_rect.top() + gap + offset, max(screen_rect.top(), screen_rect.bottom() - height + 1)),
        width,
        height,
    )
