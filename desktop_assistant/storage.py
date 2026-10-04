import json
import os
import shutil
import sys
import uuid
from copy import deepcopy
from datetime import datetime
from pathlib import Path


CONFIG_SCHEMA_VERSION = 5
LAYOUT_FIELDS = (
    "window",
    "control_panel",
    "containers",
    "container_groups",
    "layout_locked",
)
APP_ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
CONFIG_PATH = Path.home() / ".desktop_app_boxes.json"
CONFIG_BACKUP_PATH = Path.home() / ".desktop_app_boxes.backup.json"
CONFIG_BACKUP_DIR = Path.home() / ".desktop-assistant-backups"
FILE_OPERATION_LOG_PATH = Path.home() / ".desktop-assistant-operations.jsonl"
ERROR_LOG_PATH = APP_ROOT / "desktop-assistant-error.log"
LEGACY_SHORTCUT_STORAGE_DIR = Path.home() / ".desktop-assistant-shortcuts"
SHORTCUT_STORAGE_DIR = None
AUTOSTART_SOURCE_PATH = APP_ROOT / "run-desktop-assistant.vbs"
AUTOSTART_SHORTCUT_PATH = (
    Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    / "Microsoft"
    / "Windows"
    / "Start Menu"
    / "Programs"
    / "Startup"
    / "Desktop Assistant.cmd"
)
LEGACY_AUTOSTART_SHORTCUT_PATH = AUTOSTART_SHORTCUT_PATH.with_suffix(".vbs")
AUTOSTART_RUN_VALUE_NAME = "Desktop Assistant"
RECOVERY_BOX_NAME = "待恢复"
_save_error_handler = None

DEFAULT_BOX_ORDER = ["开发", "游戏", "学习办公", "项目文件", "通信会议", "工具", "其他"]
LEGACY_BOX_NAME_MAP = {
    "寮€鍙?": "开发",
    "娓告垙": "游戏",
    "瀛︿範鍔炲叕": "学习办公",
    "椤圭洰鏂囦欢": "项目文件",
    "閫氫俊浼氳": "通信会议",
    "宸ュ叿": "工具",
    "鍏朵粬": "其他",
}


def set_save_error_handler(handler):
    global _save_error_handler
    _save_error_handler = handler


def notify_save_error(error):
    if not _save_error_handler:
        return
    try:
        _save_error_handler(str(error))
    except Exception:
        pass


def windows_known_desktop_dir():
    if os.name != "nt":
        return None

    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        ) as key:
            value, _value_type = winreg.QueryValueEx(key, "Desktop")
        return Path(os.path.expandvars(value))
    except (OSError, TypeError):
        return None


def user_desktop_candidates():
    candidates = []
    known_desktop = windows_known_desktop_dir()
    if known_desktop:
        candidates.append(known_desktop)

    for variable in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        root = os.environ.get(variable)
        if root:
            candidates.append(Path(root) / "Desktop")
    candidates.append(Path.home() / "Desktop")

    result = []
    seen = set()
    for path in candidates:
        key = str(path).casefold()
        if key not in seen:
            seen.add(key)
            result.append(path)
    return result


def preferred_desktop_dir():
    candidates = user_desktop_candidates()
    return next((path for path in candidates if path.exists()), candidates[-1])


SHORTCUT_STORAGE_DIR = preferred_desktop_dir() / "桌面助手收纳"


def storage_dirs(include_missing=False):
    result = []
    seen = set()
    for path in (SHORTCUT_STORAGE_DIR, LEGACY_SHORTCUT_STORAGE_DIR):
        key = str(path).casefold()
        if key in seen or (not include_missing and not path.exists()):
            continue
        seen.add(key)
        result.append(path)
    return result


def storage_items():
    items = []
    seen = set()
    for folder in storage_dirs():
        try:
            children = sorted(folder.iterdir(), key=lambda item: item.name.casefold())
        except OSError:
            continue
        for path in children:
            if path.name.casefold() == "desktop.ini":
                continue
            key = str(path).casefold()
            if key not in seen:
                seen.add(key)
                items.append(path)
    return items


def legacy_storage_items():
    if not LEGACY_SHORTCUT_STORAGE_DIR.exists():
        return []
    try:
        return [
            path
            for path in sorted(LEGACY_SHORTCUT_STORAGE_DIR.iterdir(), key=lambda item: item.name.casefold())
            if path.name.casefold() != "desktop.ini"
        ]
    except OSError:
        return []


def is_storage_root(path):
    key = str(Path(path)).casefold()
    return any(key == str(folder).casefold() for folder in storage_dirs(include_missing=True))


def rewrite_indexed_path_prefix(config, source, target):
    source = Path(source)
    target = Path(target)
    changed = 0
    for box in config.get("boxes", []):
        for app in box.get("apps", []):
            app_path = str(app.get("path", "")).strip()
            if not app_path or app_path.casefold().startswith("shell:"):
                continue
            candidate = Path(app_path)
            if str(candidate).casefold() == str(source).casefold():
                app["path"] = str(target)
                changed += 1
                continue
            try:
                relative = candidate.resolve().relative_to(source.resolve())
            except (ValueError, OSError):
                continue
            app["path"] = str(target / relative)
            changed += 1
    return changed


def desktop_dirs():
    dirs = user_desktop_candidates()
    dirs.append(Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop")
    return [path for path in dirs if path.exists()]


def shortcut_scan_dirs():
    dirs = desktop_dirs()
    dirs.extend(storage_dirs())
    return dirs


def indexed_paths(config):
    paths = set()
    for box in config.get("boxes", []):
        for app in box.get("apps", []):
            path = str(app.get("path", "")).strip()
            if path and not path.casefold().startswith("shell:"):
                paths.add(path.casefold())
    return paths


def unindexed_storage_items(config):
    known_paths = indexed_paths(config)
    return [
        path
        for path in storage_items()
        if str(path).casefold() not in known_paths
    ]


def missing_indexed_items(config):
    missing = []
    for box in config.get("boxes", []):
        for app in box.get("apps", []):
            path = str(app.get("path", "")).strip()
            if not path or path.casefold().startswith("shell:"):
                continue
            if not Path(path).exists():
                missing.append(dict(app))
    return missing


def unique_path(folder, filename):
    target = folder / filename
    if not target.exists():
        return target

    stem = target.stem
    suffix = target.suffix
    index = 2
    while True:
        candidate = folder / f"{stem} ({index}){suffix}"
        if not candidate.exists():
            return candidate
        index += 1


def shortcut_files(folder, include_all=False):
    if not folder.exists():
        return []

    return [
        path
        for path in folder.iterdir()
        if path.name.casefold() != "desktop.ini"
        and (
            include_all
            or (path.is_file() and path.suffix.casefold() in {".lnk", ".url"})
        )
    ]


def is_inside_folder(path, folder):
    try:
        Path(path).resolve().relative_to(Path(folder).resolve())
        return True
    except ValueError:
        return False
    except OSError:
        return False


def clean_shortcut_name(path):
    return path.stem.strip()


def icon_file_from_url(path):
    try:
        with open(path, "r", encoding="utf-8-sig", errors="ignore") as file:
            for line in file:
                key, separator, value = line.partition("=")
                if separator and key.strip().casefold() == "iconfile":
                    return os.path.expandvars(os.path.expanduser(value.strip()))
    except OSError:
        return ""

    return ""


def removed_default_boxes(config_or_boxes=None):
    if isinstance(config_or_boxes, dict):
        return set(config_or_boxes.get("removed_default_boxes", []))
    return set()


def default_box_names(config_or_boxes=None):
    removed = removed_default_boxes(config_or_boxes)
    return [name for name in DEFAULT_BOX_ORDER if name not in removed]


def normalize_box_name(name):
    return LEGACY_BOX_NAME_MAP.get(name, name)


def migrate_legacy_box_names(config):
    changed = False
    for box in config.get("boxes", []):
        name = box.get("name")
        normalized = normalize_box_name(name)
        if normalized != name:
            box["name"] = normalized
            changed = True

    removed_defaults = config.get("removed_default_boxes", [])
    normalized_removed = []
    for name in removed_defaults:
        normalized = normalize_box_name(name)
        if normalized != name:
            changed = True
        if normalized not in normalized_removed:
            normalized_removed.append(normalized)
    if removed_defaults != normalized_removed:
        config["removed_default_boxes"] = normalized_removed
        changed = True

    normalized_groups = []
    for group in config.get("container_groups", []):
        normalized_group = []
        for name in group:
            normalized = normalize_box_name(name)
            if normalized != name:
                changed = True
            if normalized not in normalized_group:
                normalized_group.append(normalized)
        normalized_groups.append(normalized_group)
    if config.get("container_groups", []) != normalized_groups:
        config["container_groups"] = normalized_groups
        changed = True

    containers = config.get("containers", {})
    normalized_containers = {}
    for key, value in containers.items():
        normalized_key = key
        if isinstance(key, str) and key.startswith("group:"):
            names = [normalize_box_name(name) for name in key.removeprefix("group:").split("||")]
            normalized_key = "group:" + "||".join(names)
        if normalized_key != key:
            changed = True
        normalized_containers[normalized_key] = value
    if containers != normalized_containers:
        config["containers"] = normalized_containers
        changed = True

    return changed


def normalize_container_identity_data(target, boxes):
    if not isinstance(target, dict):
        return False

    changed = False
    valid_ids = {str(box.get("id", "")).strip() for box in boxes if str(box.get("id", "")).strip()}
    name_to_id = {
        str(box.get("name", "")).strip(): str(box.get("id", "")).strip()
        for box in boxes
        if str(box.get("name", "")).strip() and str(box.get("id", "")).strip()
    }

    def identity_for(member):
        value = str(member).strip()
        if value in valid_ids:
            return value
        return name_to_id.get(value, "")

    groups = target.get("container_groups", [])
    normalized_groups = []
    if isinstance(groups, list):
        for group in groups:
            if not isinstance(group, list):
                changed = True
                continue
            normalized_group = []
            for member in group:
                identity = identity_for(member)
                if identity and identity not in normalized_group:
                    normalized_group.append(identity)
            if len(normalized_group) >= 2:
                normalized_groups.append(normalized_group)
            elif group:
                changed = True
    if normalized_groups != groups:
        target["container_groups"] = normalized_groups
        changed = True

    containers = target.get("containers", {})
    normalized_containers = {}
    if isinstance(containers, dict):
        for key, value in containers.items():
            key_text = str(key)
            identities = []
            if key_text.startswith("group:"):
                identities = [
                    identity_for(member)
                    for member in key_text.removeprefix("group:").split("||")
                ]
                identities = [identity for identity in identities if identity]
            elif key_text.startswith("box:"):
                identity = identity_for(key_text.removeprefix("box:"))
                identities = [identity] if identity else []
            elif key_text.isdigit():
                index = int(key_text)
                if 0 <= index < len(boxes):
                    identities = [str(boxes[index].get("id", "")).strip()]

            if not identities:
                changed = True
                continue
            normalized_key = (
                "box:" + identities[0]
                if len(identities) == 1
                else "group:" + "||".join(identities)
            )
            normalized_containers[normalized_key] = value
            if normalized_key != key_text:
                changed = True
    if normalized_containers != containers:
        target["containers"] = normalized_containers
        changed = True
    return changed


def normalize_layout_snapshot(layout, boxes=None):
    if not isinstance(layout, dict):
        return None

    normalized = {
        "name": str(layout.get("name", "")).strip() or "未命名布局",
        "created_at": str(layout.get("created_at", "")).strip(),
    }
    if layout.get("internal"):
        normalized["internal"] = True
    if isinstance(layout.get("display_environment"), list):
        normalized["display_environment"] = deepcopy(layout["display_environment"])
    for key in LAYOUT_FIELDS:
        value = layout.get(key)
        if key in {"window", "control_panel", "containers"} and isinstance(value, dict):
            normalized[key] = deepcopy(value)
        elif key == "container_groups" and isinstance(value, list):
            normalized[key] = deepcopy(value)
        elif key == "layout_locked" and isinstance(value, bool):
            normalized[key] = value
    if boxes:
        normalize_container_identity_data(normalized, boxes)
    return normalized


def migrate_layout_snapshots(config):
    changed = False
    saved_layout = config.get("saved_layout")
    if saved_layout is not None:
        normalized = normalize_layout_snapshot(saved_layout, config.get("boxes", []))
        if normalized is None:
            config.pop("saved_layout", None)
            changed = True
        elif normalized != saved_layout:
            config["saved_layout"] = normalized
            changed = True

    layouts = config.get("saved_layouts", [])
    normalized_layouts = []
    if isinstance(layouts, list):
        normalized_layouts = [
            normalized
            for layout in layouts
            if (normalized := normalize_layout_snapshot(layout, config.get("boxes", []))) is not None
        ]
    if normalized_layouts != layouts:
        config["saved_layouts"] = normalized_layouts
        changed = True

    recovery_layouts = config.get("layout_recovery_snapshots", [])
    normalized_recovery_layouts = []
    if isinstance(recovery_layouts, list):
        normalized_recovery_layouts = [
            normalized
            for layout in recovery_layouts
            if (normalized := normalize_layout_snapshot(layout, config.get("boxes", []))) is not None
        ][-5:]
    if normalized_recovery_layouts != recovery_layouts:
        config["layout_recovery_snapshots"] = normalized_recovery_layouts
        changed = True
    return changed


def normalize_config(config):
    if not isinstance(config, dict):
        config = {}

    changed = config.get("schema_version") != CONFIG_SCHEMA_VERSION
    config["schema_version"] = CONFIG_SCHEMA_VERSION
    for removed_key in ("tasks", "recent_tasks", "pet", "features"):
        if removed_key in config:
            config.pop(removed_key, None)
            changed = True

    typed_defaults = {
        "window": {},
        "control_panel": {},
        "containers": {},
        "container_groups": [],
        "removed_default_boxes": [],
        "boxes": [],
        "saved_layouts": [],
        "layout_recovery_snapshots": [],
        "close_to_tray": True,
        "silent_start_on_autostart": True,
        "tray_notification_shown": False,
    }
    for key, default in typed_defaults.items():
        if not isinstance(config.get(key), type(default)):
            config[key] = default.copy() if isinstance(default, (dict, list)) else default
            changed = True

    valid_boxes = []
    for box in config["boxes"]:
        if not isinstance(box, dict):
            changed = True
            continue
        name = str(box.get("name", "")).strip()
        apps = box.get("apps", [])
        if not name or not isinstance(apps, list):
            changed = True
            continue
        valid_apps = [
            app
            for app in apps
            if (
                isinstance(app, dict)
                and str(app.get("path", "")).strip()
                and app.get("kind") not in {"shell", "virtual"}
                and not str(app.get("path", "")).casefold().startswith("shell:")
            )
        ]
        if valid_apps != apps:
            changed = True
        normalized_box = dict(box)
        box_id = str(normalized_box.get("id", "")).strip()
        if not box_id:
            normalized_box["id"] = uuid.uuid4().hex
            changed = True
        normalized_box["name"] = name
        normalized_apps = []
        for app in valid_apps:
            normalized_app = dict(app)
            if not str(normalized_app.get("id", "")).strip():
                normalized_app["id"] = uuid.uuid4().hex
                changed = True
            normalized_apps.append(normalized_app)
        normalized_box["apps"] = normalized_apps
        valid_boxes.append(normalized_box)
    if valid_boxes != config["boxes"]:
        config["boxes"] = valid_boxes
        changed = True

    if normalize_container_identity_data(config, config["boxes"]):
        changed = True
    if migrate_layout_snapshots(config):
        changed = True
    return config, changed


def restore_missing_boxes(config):
    boxes = config.get("boxes", [])
    if boxes:
        return False

    restored_boxes = []
    restored_source = None
    for layout_key in ("saved_layout",):
        layout = config.get(layout_key)
        if isinstance(layout, dict) and isinstance(layout.get("boxes"), list) and layout["boxes"]:
            restored_boxes = layout["boxes"]
            restored_source = layout
            break

    if not restored_boxes:
        for layout in reversed(config.get("saved_layouts", [])):
            if isinstance(layout, dict) and isinstance(layout.get("boxes"), list) and layout["boxes"]:
                restored_boxes = layout["boxes"]
                restored_source = layout
                break

    if not restored_boxes:
        backup = load_backup_config()
        if isinstance(backup, dict):
            restored_boxes = backup.get("boxes", [])
            restored_source = backup

    config["removed_default_boxes"] = []
    config["boxes"] = restored_boxes if restored_boxes else scan_desktop_apps(config=config)
    if isinstance(restored_source, dict):
        for key in ("containers", "container_groups", "layout_locked", "window", "control_panel"):
            if key in restored_source and key not in config:
                config[key] = restored_source[key]
    return True


def config_has_user_data(config):
    if not isinstance(config, dict):
        return False
    if config.get("boxes"):
        return True
    if config.get("saved_layouts") or isinstance(config.get("saved_layout"), dict):
        return True
    return False


def config_has_layout_data(config):
    return config_has_user_data(config)


def load_backup_config():
    if not CONFIG_BACKUP_PATH.exists():
        return None

    try:
        with open(CONFIG_BACKUP_PATH, "r", encoding="utf-8") as file:
            return json.load(file)
    except Exception:
        return None


def backup_candidates():
    candidates = []
    if CONFIG_BACKUP_PATH.exists():
        candidates.append(CONFIG_BACKUP_PATH)
    if CONFIG_BACKUP_DIR.exists():
        candidates.extend(sorted(CONFIG_BACKUP_DIR.glob("desktop_app_boxes-*.json"), reverse=True))
    return candidates


def load_backup_configs():
    for path in backup_candidates():
        try:
            with open(path, "r", encoding="utf-8") as file:
                config = json.load(file)
            if config_has_user_data(config):
                yield config
        except Exception:
            continue


def backup_existing_config(limit=25):
    if not CONFIG_PATH.exists():
        return

    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as file:
            previous_config = json.load(file)
    except (OSError, json.JSONDecodeError):
        return

    if not config_has_user_data(previous_config):
        return

    try:
        shutil.copy2(CONFIG_PATH, CONFIG_BACKUP_PATH)
        CONFIG_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        backups = sorted(
            CONFIG_BACKUP_DIR.glob("desktop_app_boxes-*.json"),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        create_archive = True
        if backups:
            try:
                content_changed = backups[0].read_bytes() != CONFIG_PATH.read_bytes()
                old_enough = datetime.now().timestamp() - backups[0].stat().st_mtime >= 60
                create_archive = content_changed and old_enough
            except OSError:
                create_archive = True
        if create_archive:
            timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            shutil.copy2(CONFIG_PATH, CONFIG_BACKUP_DIR / f"desktop_app_boxes-{timestamp}.json")

        backups = sorted(CONFIG_BACKUP_DIR.glob("desktop_app_boxes-*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
        for old_backup in backups[limit:]:
            try:
                old_backup.unlink()
            except OSError:
                pass
    except OSError:
        return


def scan_desktop_apps(existing_boxes=None, config=None):
    box_names = list(default_box_names(config))
    box_metadata = {}
    existing_by_path = {}
    existing_by_name = {}
    existing_app_by_path = {}
    existing_app_by_name = {}
    virtual_apps_by_box = {}

    for box in existing_boxes or []:
        box_name = box.get("name", "其他")
        if box_name not in box_names:
            box_names.append(box_name)
        box_metadata[box_name] = {
            key: value
            for key, value in box.items()
            if key not in {"name", "apps"}
        }
        for app in box.get("apps", []):
            if app.get("kind") in {"shell", "virtual", "reference"} or str(app.get("path", "")).casefold().startswith("shell:"):
                virtual_apps_by_box.setdefault(box_name, []).append(app)
                continue

            app_path = app.get("path", "")
            if app_path:
                existing_by_path[app_path.casefold()] = box_name
                existing_app_by_path[app_path.casefold()] = app
            app_name = app.get("name", "")
            if app_name:
                existing_by_name[app_name.casefold()] = box_name
                existing_app_by_name[app_name.casefold()] = app

    boxes = {name: [] for name in box_names}
    seen_paths = set()

    storage_paths = {str(path).casefold() for path in storage_dirs()}
    for folder in shortcut_scan_dirs():
        for path in sorted(folder.iterdir(), key=lambda item: item.name.casefold()):
            if path.name.casefold() == "desktop.ini":
                continue

            if str(folder).casefold() not in storage_paths and path.suffix.casefold() not in {".lnk", ".url"}:
                continue

            resolved = str(path)
            if resolved.casefold() in seen_paths:
                continue

            seen_paths.add(resolved.casefold())
            app = {"name": clean_shortcut_name(path), "path": resolved}
            existing_app = existing_app_by_path.get(
                resolved.casefold(),
                existing_app_by_name.get(app["name"].casefold()),
            )
            if existing_app:
                app = {**existing_app, **app}
            box_name = existing_by_path.get(
                resolved.casefold(),
                existing_by_name.get(app["name"].casefold(), "其他"),
            )
            if box_name == "其他" and "其他" not in boxes:
                box_name = RECOVERY_BOX_NAME
                if box_name not in boxes:
                    boxes[box_name] = []
                    box_names.append(box_name)
            boxes.setdefault(box_name, []).append(app)

    for box_name, apps in virtual_apps_by_box.items():
        if box_name not in boxes:
            continue
        existing_paths = {app.get("path", "").casefold() for app in boxes[box_name]}
        for app in apps:
            app_path = app.get("path", "").casefold()
            if app_path and app_path not in existing_paths:
                boxes[box_name].append(app)
                existing_paths.add(app_path)

    result = []
    for name in box_names:
        box = {"name": name, "apps": boxes[name]}
        box.update(box_metadata.get(name, {}))
        result.append(box)
    return result


def default_config():
    return {
        "schema_version": CONFIG_SCHEMA_VERSION,
        "window": {
            "width": 680,
            "height": 460,
            "x_ratio": 0.72,
            "y_ratio": 0.18,
        },
        "removed_default_boxes": [],
        "boxes": scan_desktop_apps(),
    }


def save_config(config):
    try:
        normalize_config(config)
        backup_existing_config()
        temp_path = CONFIG_PATH.with_suffix(CONFIG_PATH.suffix + ".tmp")
        with open(temp_path, "w", encoding="utf-8") as file:
            json.dump(config, file, ensure_ascii=False, indent=4)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp_path, CONFIG_PATH)
        return True
    except (OSError, TypeError, ValueError) as error:
        notify_save_error(error)
        return False


def load_config():
    if not CONFIG_PATH.exists():
        config = next(load_backup_configs(), None) or default_config()
        if not isinstance(config.get("boxes"), list) or not config.get("boxes"):
            restore_missing_boxes(config)
        config, _changed = normalize_config(config)
        migrate_legacy_box_names(config)
        save_config(config)
        return config

    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as file:
            config = json.load(file)
    except Exception:
        config = next(load_backup_configs(), None)
        if config is None:
            config = default_config()
        if not isinstance(config.get("boxes"), list) or not config.get("boxes"):
            restore_missing_boxes(config)
        config, _changed = normalize_config(config)
        migrate_legacy_box_names(config)
        save_config(config)
        return config

    changed = False
    if not isinstance(config.get("boxes"), list) or not config.get("boxes"):
        if restore_missing_boxes(config):
            changed = True

    config, normalized = normalize_config(config)
    if normalized:
        changed = True
    if migrate_legacy_box_names(config):
        changed = True
    existing_names = {box.get("name") for box in config.get("boxes", [])}
    for box_name in default_box_names(config):
        if box_name not in existing_names:
            config.setdefault("boxes", []).append({"name": box_name, "apps": []})
            changed = True

    if changed:
        save_config(config)

    return config
