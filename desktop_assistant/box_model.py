from pathlib import Path

from desktop_assistant.storage import DEFAULT_BOX_ORDER, clean_shortcut_name


GROUP_PREFIX = "group:"
GROUP_SEPARATOR = "||"


def box_name(config, box_index):
    boxes = config.get("boxes", [])
    if not 0 <= box_index < len(boxes):
        return ""
    return boxes[box_index].get("name", f"box-{box_index}")


def box_index_by_name(config, name):
    for index, box in enumerate(config.get("boxes", [])):
        if box.get("name") == name:
            return index
    return -1


def normalize_container_groups(config):
    box_names = {box.get("name") for box in config.get("boxes", [])}
    normalized = []
    used = set()

    for group in config.get("container_groups", []):
        clean_group = []
        for name in group:
            if name in box_names and name not in clean_group:
                clean_group.append(name)
        if len(clean_group) < 2:
            continue
        normalized.append(clean_group)
        used.update(clean_group)

    config["container_groups"] = normalized
    return normalized


def group_key_for_names(names):
    return GROUP_PREFIX + GROUP_SEPARATOR.join(names)


def group_key_for_indices(config, indices):
    names = [box_name(config, index) for index in indices]
    names = [name for name in names if name]
    if len(names) == 1:
        index = box_index_by_name(config, names[0])
        return str(index)
    return group_key_for_names(names)


def group_indices_for_box(config, box_index):
    name = box_name(config, box_index)
    if not name:
        return []

    for group in normalize_container_groups(config):
        if name in group:
            return [box_index_by_name(config, group_name) for group_name in group if box_index_by_name(config, group_name) >= 0]

    return [box_index]


def grouped_container_indices(config):
    groups = normalize_container_groups(config)
    grouped_names = {name for group in groups for name in group}
    result = []

    for group in groups:
        indices = [box_index_by_name(config, name) for name in group]
        indices = [index for index in indices if index >= 0]
        if indices:
            result.append(indices)

    for index, box in enumerate(config.get("boxes", [])):
        if box.get("name") not in grouped_names:
            result.append([index])

    return result


def merge_container_groups(config, source_box_index, target_box_index):
    source_names = [box_name(config, index) for index in group_indices_for_box(config, source_box_index)]
    target_names = [box_name(config, index) for index in group_indices_for_box(config, target_box_index)]
    merged_names = []

    for name in target_names + source_names:
        if name and name not in merged_names:
            merged_names.append(name)

    if len(merged_names) < 2:
        return []

    config["container_groups"] = [
        group
        for group in normalize_container_groups(config)
        if not any(name in merged_names for name in group)
    ]
    config["container_groups"].append(merged_names)
    return [box_index_by_name(config, name) for name in merged_names if box_index_by_name(config, name) >= 0]


def detach_box_from_group(config, box_index):
    name = box_name(config, box_index)
    if not name:
        return []

    new_groups = []
    detached = False
    remaining_names = []

    for group in normalize_container_groups(config):
        if name not in group:
            new_groups.append(group)
            continue

        detached = True
        remaining_names = [group_name for group_name in group if group_name != name]
        if len(remaining_names) >= 2:
            new_groups.append(remaining_names)

    config["container_groups"] = new_groups
    if not detached:
        return []

    return [box_index_by_name(config, group_name) for group_name in remaining_names if box_index_by_name(config, group_name) >= 0]


def move_app(config, source_box_index, source_app_index, target_box_index):
    boxes = config.get("boxes", [])
    if source_box_index == target_box_index:
        return False

    if not (0 <= source_box_index < len(boxes) and 0 <= target_box_index < len(boxes)):
        return False

    source_apps = boxes[source_box_index].get("apps", [])
    target_apps = boxes[target_box_index].setdefault("apps", [])
    if not 0 <= source_app_index < len(source_apps):
        return False

    app = source_apps.pop(source_app_index)
    target_apps.append(app)
    return True


def remove_app(config, box_index, app_index):
    boxes = config.get("boxes", [])
    if not 0 <= box_index < len(boxes):
        return False

    apps = boxes[box_index].get("apps", [])
    if not 0 <= app_index < len(apps):
        return False

    apps.pop(app_index)
    return True


def add_app(config, target_box_index, shortcut_path, previous_path=None):
    boxes = config.get("boxes", [])
    if not 0 <= target_box_index < len(boxes):
        return False

    shortcut_path = Path(shortcut_path)
    stale_paths = {str(shortcut_path).casefold()}
    if previous_path:
        stale_paths.add(str(previous_path).casefold())

    for box in boxes:
        apps = box.get("apps", [])
        box["apps"] = [
            app
            for app in apps
            if app.get("path", "").casefold() not in stale_paths
        ]

    boxes[target_box_index].setdefault("apps", []).append(
        {"name": clean_shortcut_name(shortcut_path), "path": str(shortcut_path)}
    )
    return True


def add_app_entry(config, target_box_index, app):
    boxes = config.get("boxes", [])
    if not 0 <= target_box_index < len(boxes):
        return False

    app_path = app.get("path", "")
    if not app_path:
        return False

    stale_path = app_path.casefold()
    for box in boxes:
        apps = box.get("apps", [])
        box["apps"] = [
            existing
            for existing in apps
            if existing.get("path", "").casefold() != stale_path
        ]

    boxes[target_box_index].setdefault("apps", []).append(dict(app))
    return True


def other_box_index(config):
    boxes = config.get("boxes", [])
    for index, box in enumerate(boxes):
        if box.get("name") == "其他":
            return index

    return -1


def dissolve_box(config, box_index):
    boxes = config.get("boxes", [])
    if not 0 <= box_index < len(boxes):
        return {"ok": False, "removed": False, "message": "收纳盒不存在"}

    box = boxes[box_index]
    box_name = box.get("name", "未命名")
    moved_count = len(box.get("apps", []))

    if box_name == "其他":
        removed_defaults = config.setdefault("removed_default_boxes", [])
        if box_name not in removed_defaults:
            removed_defaults.append(box_name)
        config["boxes"].pop(box_index)
        return {
            "ok": True,
            "removed": True,
            "name": box_name,
            "moved_count": moved_count,
            "message": f"已移除“其他”收纳盒和其中 {moved_count} 个项目的归类记录。",
        }

    target_index = other_box_index(config)
    moved_to_other = target_index >= 0
    if moved_to_other:
        target_box = config["boxes"][target_index]
        target_box.setdefault("apps", []).extend(box.get("apps", []))

    if box_name in DEFAULT_BOX_ORDER:
        removed_defaults = config.setdefault("removed_default_boxes", [])
        if box_name not in removed_defaults:
            removed_defaults.append(box_name)

    config["boxes"].pop(box_index)

    return {
        "ok": True,
        "removed": True,
        "name": box_name,
        "moved_count": moved_count,
        "moved_to_other": moved_to_other,
        "message": f"已将 {moved_count} 个项目移到“其他”。" if moved_to_other else f"已移除“{box_name}”收纳盒和其中 {moved_count} 个项目的归类记录。",
    }
