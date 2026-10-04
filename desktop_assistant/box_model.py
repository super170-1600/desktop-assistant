from pathlib import Path

from desktop_assistant.storage import DEFAULT_BOX_ORDER, clean_shortcut_name


GROUP_PREFIX = "group:"
GROUP_SEPARATOR = "||"
BOX_PREFIX = "box:"


def box_name(config, box_index):
    boxes = config.get("boxes", [])
    if not 0 <= box_index < len(boxes):
        return ""
    return boxes[box_index].get("name", f"box-{box_index}")


def box_identity(config, box_index):
    boxes = config.get("boxes", [])
    if not 0 <= box_index < len(boxes):
        return ""
    return str(boxes[box_index].get("id", "")).strip() or box_name(config, box_index)


def box_index_by_name(config, name):
    for index, box in enumerate(config.get("boxes", [])):
        if box.get("name") == name:
            return index
    return -1


def box_index_by_identity(config, identity):
    for index, box in enumerate(config.get("boxes", [])):
        if identity in {box.get("id"), box.get("name")}:
            return index
    return -1


def normalize_container_groups(config):
    valid_identities = {box_identity(config, index) for index, _box in enumerate(config.get("boxes", []))}
    normalized = []

    for group in config.get("container_groups", []):
        clean_group = []
        for member in group:
            index = box_index_by_identity(config, member)
            identity = box_identity(config, index)
            if identity in valid_identities and identity not in clean_group:
                clean_group.append(identity)
        if len(clean_group) < 2:
            continue
        normalized.append(clean_group)

    config["container_groups"] = normalized
    return normalized


def group_key_for_identities(identities):
    return GROUP_PREFIX + GROUP_SEPARATOR.join(identities)


def group_key_for_indices(config, indices):
    identities = [box_identity(config, index) for index in indices]
    identities = [identity for identity in identities if identity]
    if len(identities) == 1:
        return BOX_PREFIX + identities[0]
    return group_key_for_identities(identities)


def group_indices_for_box(config, box_index):
    identity = box_identity(config, box_index)
    if not identity:
        return []

    for group in normalize_container_groups(config):
        if identity in group:
            return [
                box_index_by_identity(config, group_identity)
                for group_identity in group
                if box_index_by_identity(config, group_identity) >= 0
            ]

    return [box_index]


def grouped_container_indices(config):
    groups = normalize_container_groups(config)
    grouped_identities = {identity for group in groups for identity in group}
    result = []

    for group in groups:
        indices = [box_index_by_identity(config, identity) for identity in group]
        indices = [index for index in indices if index >= 0]
        if indices:
            result.append(indices)

    for index, box in enumerate(config.get("boxes", [])):
        if box_identity(config, index) not in grouped_identities:
            result.append([index])

    return result


def merge_container_groups(config, source_box_index, target_box_index):
    source_identities = [box_identity(config, index) for index in group_indices_for_box(config, source_box_index)]
    target_identities = [box_identity(config, index) for index in group_indices_for_box(config, target_box_index)]
    merged_identities = []

    for identity in target_identities + source_identities:
        if identity and identity not in merged_identities:
            merged_identities.append(identity)

    if len(merged_identities) < 2:
        return []

    config["container_groups"] = [
        group
        for group in normalize_container_groups(config)
        if not any(identity in merged_identities for identity in group)
    ]
    config["container_groups"].append(merged_identities)
    return [
        box_index_by_identity(config, identity)
        for identity in merged_identities
        if box_index_by_identity(config, identity) >= 0
    ]


def detach_box_from_group(config, box_index):
    identity = box_identity(config, box_index)
    if not identity:
        return []

    new_groups = []
    detached = False
    remaining_identities = []

    for group in normalize_container_groups(config):
        if identity not in group:
            new_groups.append(group)
            continue

        detached = True
        remaining_identities = [group_identity for group_identity in group if group_identity != identity]
        if len(remaining_identities) >= 2:
            new_groups.append(remaining_identities)

    config["container_groups"] = new_groups
    if not detached:
        return []

    return [
        box_index_by_identity(config, group_identity)
        for group_identity in remaining_identities
        if box_index_by_identity(config, group_identity) >= 0
    ]


def move_app(config, source_box_index, source_app_index, target_box_index, target_app_index=None):
    boxes = config.get("boxes", [])
    if not (0 <= source_box_index < len(boxes) and 0 <= target_box_index < len(boxes)):
        return False

    source_apps = boxes[source_box_index].get("apps", [])
    target_apps = boxes[target_box_index].setdefault("apps", [])
    if not 0 <= source_app_index < len(source_apps):
        return False

    app = source_apps.pop(source_app_index)
    if target_app_index is None:
        target_apps.append(app)
        return True

    if source_box_index == target_box_index and target_app_index > source_app_index:
        target_app_index -= 1
    target_app_index = max(0, min(target_app_index, len(target_apps)))
    if source_box_index == target_box_index and target_app_index == source_app_index:
        source_apps.insert(source_app_index, app)
        return False

    target_apps.insert(target_app_index, app)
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


def _app_name(app):
    return str(app.get("name", "")).casefold()


def _app_path(app):
    return str(app.get("path", ""))


def _app_type(app):
    path = _app_path(app)
    if not path:
        return ("", _app_name(app))
    if path.casefold().startswith("shell:"):
        return ("system", _app_name(app))

    target = Path(path)
    if target.exists() and target.is_dir():
        return ("folder", _app_name(app))
    return (target.suffix.casefold().lstrip("."), _app_name(app))


def _app_modified_time(app):
    path = _app_path(app)
    if not path or path.casefold().startswith("shell:"):
        return 0

    try:
        return Path(path).stat().st_mtime
    except OSError:
        return 0


def app_display_groups(apps):
    """Group duplicate shortcuts for display without deleting stored entries."""
    groups = []
    group_by_key = {}
    for index, app in enumerate(apps):
        path = str(app.get("path", "")).strip()
        normalized_path = path.casefold()
        suffix = Path(path).suffix.casefold()
        name = str(app.get("name", "")).strip().casefold()

        # Desktop and Public Desktop often contain separate shortcuts for the
        # same program.  Fold those by display name, while keeping ordinary
        # files with the same name distinct.
        if suffix in {".lnk", ".url"} and name:
            key = ("shortcut", name)
        else:
            key = ("path", normalized_path) if normalized_path else ("entry", index)

        group = group_by_key.get(key)
        if group is None:
            group = {"app": app, "app_index": index, "indices": [index]}
            group_by_key[key] = group
            groups.append(group)
        else:
            group["indices"].append(index)

    return groups


def sort_apps(config, box_index, sort_key, reverse=False):
    boxes = config.get("boxes", [])
    if not 0 <= box_index < len(boxes):
        return False

    apps = boxes[box_index].get("apps", [])
    if len(apps) < 2:
        return False

    if sort_key == "name":
        key = lambda app: (_app_name(app), _app_type(app), _app_path(app).casefold())
    elif sort_key == "type":
        key = lambda app: (_app_type(app), _app_name(app), _app_path(app).casefold())
    elif sort_key == "modified":
        if reverse:
            key = lambda app: (-_app_modified_time(app), _app_name(app), _app_path(app).casefold())
        else:
            key = lambda app: (_app_modified_time(app), _app_name(app), _app_path(app).casefold())
        reverse = False
    else:
        return False

    before = [app.copy() for app in apps]
    apps.sort(key=key, reverse=reverse)
    return before != apps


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
