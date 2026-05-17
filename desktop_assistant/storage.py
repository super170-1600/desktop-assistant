import json
import os
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = Path.home() / ".desktop_app_boxes.json"
ERROR_LOG_PATH = APP_ROOT / "desktop-assistant-error.log"
SHORTCUT_STORAGE_DIR = Path.home() / ".desktop-assistant-shortcuts"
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

DEFAULT_BOX_ORDER = ["开发", "游戏", "学习办公", "项目文件", "通信会议", "工具", "其他"]


def desktop_dirs():
    dirs = [Path.home() / "Desktop", Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop"]
    return [path for path in dirs if path.exists()]


def shortcut_scan_dirs():
    dirs = desktop_dirs()
    if SHORTCUT_STORAGE_DIR.exists():
        dirs.append(SHORTCUT_STORAGE_DIR)
    return dirs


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


def scan_desktop_apps(existing_boxes=None, config=None):
    box_names = list(default_box_names(config))
    box_metadata = {}
    existing_by_path = {}
    existing_by_name = {}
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
            app_name = app.get("name", "")
            if app_name:
                existing_by_name[app_name.casefold()] = box_name

    boxes = {name: [] for name in box_names}
    seen_paths = set()

    for folder in shortcut_scan_dirs():
        for path in sorted(folder.iterdir(), key=lambda item: item.name.casefold()):
            if path.name.casefold() == "desktop.ini":
                continue

            if folder != SHORTCUT_STORAGE_DIR and path.suffix.casefold() not in {".lnk", ".url"}:
                continue

            resolved = str(path)
            if resolved.casefold() in seen_paths:
                continue

            seen_paths.add(resolved.casefold())
            app = {"name": clean_shortcut_name(path), "path": resolved}
            box_name = existing_by_path.get(
                resolved.casefold(),
                existing_by_name.get(app["name"].casefold(), "其他"),
            )
            if box_name == "其他" and "其他" not in boxes:
                continue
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
        with open(CONFIG_PATH, "w", encoding="utf-8") as file:
            json.dump(config, file, ensure_ascii=False, indent=4)
    except OSError:
        return


def load_config():
    if not CONFIG_PATH.exists():
        config = default_config()
        save_config(config)
        return config

    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as file:
            config = json.load(file)
    except Exception:
        config = default_config()
        save_config(config)
        return config

    if "boxes" not in config:
        config = default_config()
        save_config(config)

    config.setdefault("removed_default_boxes", [])

    existing_names = {box.get("name") for box in config.get("boxes", [])}
    changed = False
    for box_name in default_box_names(config):
        if box_name not in existing_names:
            config.setdefault("boxes", []).append({"name": box_name, "apps": []})
            changed = True

    if changed:
        save_config(config)

    return config
