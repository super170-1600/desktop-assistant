"""Create an isolated DeskBox profile; never move or delete original files."""
import argparse
import json
import re
import shutil
import uuid
from pathlib import Path


def make_profile(config, root):
    root = Path(root).resolve()
    widgets, links, copies, warnings = [], [], [], []
    identities = {}
    for index, box in enumerate(config.get("boxes", [])):
        name = str(box.get("name", f"分类 {index + 1}"))
        identity = str(box.get("id") or name)
        widget_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "desktop-assistant:" + identity))
        identities[identity] = identities[name] = widget_id
        folder = root / "files" / f"{index + 1:02d}-{re.sub(r'[<>:\"/\\|?*]', '_', name).strip('. ') or 'box'}"
        geometry = config.get("containers", {}).get("box:" + identity, {})
        widget = {"id": widget_id, "name": name, "isDefaultTitle": False,
                  "widgetKind": "File", "mappedFolderPath": str(folder),
                  "followsDefaultStoragePath": False, "sortMode": "Manual",
                  "viewMode": "List" if box.get("view_mode") == "list" else "Icon",
                  "x": geometry.get("x", 60 + index * 70), "y": geometry.get("y", 80),
                  "width": max(150, geometry.get("expanded_width", geometry.get("width", 300))),
                  "height": max(150, geometry.get("expanded_height", geometry.get("height", 400))),
                  "isCollapsed": bool(geometry.get("collapsed", False)),
                  "boundsCoordinateVersion": 1, "items": []}
        used = set()
        for app in box.get("apps", []):
            value = str(app.get("path", ""))
            source = Path(value)
            if not source.is_absolute() or not source.exists():
                warnings.append({"box": name, "path": value, "reason": "missing or non-filesystem item"})
                continue
            # Preserve existing shortcuts verbatim; references to other items
            # let the user compare the new UI without duplicating their data.
            copy = source.is_file() and source.suffix.lower() in {".lnk", ".url"}
            filename = source.name if copy else source.name + ".lnk"
            candidate, count = filename, 2
            while candidate.casefold() in used:
                candidate = f"{Path(filename).stem} ({count}){Path(filename).suffix}"
                count += 1
            used.add(candidate.casefold())
            target = folder / candidate
            (copies if copy else links).append({"source": str(source), "target": str(target)})
            widget["items"].append({"path": str(target), "sortOrder": len(widget["items"])})
        widgets.append(widget)
    groups = []
    for members in config.get("container_groups", []):
        ids = list(dict.fromkeys(identities[m] for m in members if m in identities))
        if len(ids) < 2:
            continue
        geometry = config.get("containers", {}).get("group:" + "||".join(members), {})
        groups.append({"id": str(uuid.uuid5(uuid.NAMESPACE_URL, "group:" + "|".join(ids))),
                       "memberIds": ids, "activeMemberId": ids[0], "navigationStyle": "Tabs",
                       "x": geometry.get("x", 100), "y": geometry.get("y", 100),
                       "width": geometry.get("expanded_width", 400),
                       "height": geometry.get("expanded_height", 400), "boundsCoordinateVersion": 1})
    settings = {"schemaVersion": 9, "language": "zh-CN", "autoStart": False,
                "autoStartDefaultApplied": True, "hasCompletedOnboarding": True,
                "hasResolvedInitialFileWidgetSetup": True,
                "defaultManagedStorageRootPath": str(root / "files"),
                "widgets": widgets, "widgetGroups": groups}
    return settings, {"mode": "reference-preview", "copies": copies, "links": links,
                      "warnings": warnings, "originalFilesUnchanged": True}


def export_profile(config_path, output):
    config_path, output = Path(config_path), Path(output).resolve()
    config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    settings, manifest = make_profile(config, output)
    # Exclusive creation prevents overwriting an already-running profile.
    output.mkdir(parents=True, exist_ok=False)
    (output / "data").mkdir()
    shutil.copy2(config_path, output / "legacy-config.json")
    for widget in settings["widgets"]:
        Path(widget["mappedFolderPath"]).mkdir(parents=True)
    for item in manifest["copies"]:
        shutil.copy2(item["source"], item["target"])
    for name, content in (("data/settings.json", settings), ("migration-manifest.json", manifest)):
        (output / name).write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path.home() / ".desktop_app_boxes.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = export_profile(args.config, args.output)
    print(json.dumps({key: len(result[key]) for key in ("copies", "links", "warnings")}))
