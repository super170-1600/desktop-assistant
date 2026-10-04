"""Audited same-volume migration from Desktop Assistant to DeskBox."""
import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    with temp.open('w', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def inside(path, root):
    return path == root or root in path.parents


def plan(config, layout, storage, archive, allowed, workspace):
    storage, archive, workspace = map(lambda p: Path(p).resolve(), (storage, archive, workspace))
    allowed = [Path(p).resolve() for p in allowed]
    moves, widgets, seen, shortcut_keys, reserved = [], [], {}, {}, set()
    by_name = {w['name']: w for w in layout['widgets']}
    for index, box in enumerate(config['boxes']):
        widget = dict(by_name[box['name']])
        folder = storage / f'{index + 1:02d}'
        widget.update(mappedFolderPath=str(folder), followsDefaultStoragePath=True,
                      managedFolderName=folder.name, items=[])
        for app in box['apps']:
            source = Path(app['path']).absolute()
            key = str(source).casefold()
            if key in seen:
                continue
            resolved = source.resolve()
            if not any(inside(resolved, root) and resolved != root for root in allowed):
                raise ValueError(f'Source outside approved roots: {source}')
            if inside(workspace, resolved) or inside(resolved, workspace):
                raise ValueError(f'Source overlaps running project: {source}')
            if not source.exists():
                raise FileNotFoundError(source)
            if source.drive.casefold() != storage.drive.casefold():
                raise ValueError(f'Cross-volume migration requires separate handling: {source}')
            is_shortcut = source.is_file() and source.suffix.lower() in {'.lnk', '.url'}
            fingerprint = (source.name.casefold(), hashlib.sha256(source.read_bytes()).hexdigest()) if is_shortcut else None
            retired = source.name.casefold().startswith('run-desktop-assistant')
            duplicate = fingerprint in shortcut_keys if fingerprint else False
            target_root = archive / 'originals' if retired or duplicate else folder
            target = target_root / source.name
            count = 2
            while str(target).casefold() in reserved or target.exists():
                target = target_root / f'{source.stem} ({count}){source.suffix}'
                count += 1
            reserved.add(str(target).casefold())
            seen[key] = str(target)
            moves.append({'source': str(source), 'target': str(target),
                          'archive': retired or duplicate, 'directory': source.is_dir(),
                          'sha256': fingerprint[1] if fingerprint else None})
            if fingerprint:
                shortcut_keys[fingerprint] = str(target)
            if not retired and not duplicate:
                widget['items'].append({'path': str(target), 'sortOrder': len(widget['items'])})
        widgets.append(widget)
    # A parent and child cannot both be renamed in the same migration.
    sources = [Path(item['source']).resolve() for item in moves]
    for source in sources:
        if any(source != other and inside(source, other) for other in sources):
            raise ValueError(f'Overlapping source paths: {source}')
    return {'moves': moves, 'widgets': widgets, 'storage': str(storage), 'archive': str(archive)}


def apply(migration, state_path):
    state_path = Path(state_path)
    if state_path.exists():
        raise FileExistsError('Migration journal already exists; do not replay blindly.')
    state = {'status': 'started', 'moves': [], 'plan': migration}
    write(state_path, state)
    try:
        for item in migration['moves']:
            source, target = Path(item['source']), Path(item['target'])
            if not source.exists() or target.exists():
                raise FileExistsError(f'Source missing or target occupied: {source} -> {target}')
            target.parent.mkdir(parents=True, exist_ok=True)
            state['pending'] = item
            write(state_path, state)
            # Windows rename is atomic on the same volume and refuses replacement.
            source.rename(target)
            state['moves'].append(item)
            state.pop('pending', None)
            write(state_path, state)
        state['status'] = 'completed'
        write(state_path, state)
    except Exception:
        state['status'] = 'failed'
        write(state_path, state)
        rollback(state_path)
        raise


def rollback(state_path):
    state = read(state_path)
    items = list(state['moves'])
    pending = state.get('pending')
    if pending and pending not in items:
        items.append(pending)
    for item in reversed(items):
        source, target = Path(item['source']), Path(item['target'])
        if source.exists() and not target.exists():
            continue
        if source.exists() or not target.exists():
            raise RuntimeError(f'Restore conflict; files preserved: {source} / {target}')
        source.parent.mkdir(parents=True, exist_ok=True)
        target.rename(source)
    state['status'] = 'rolled_back'
    write(state_path, state)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['plan', 'apply', 'rollback'])
    parser.add_argument('--home', type=Path, required=True)
    args = parser.parse_args()
    workspace = Path(__file__).resolve().parents[1]
    archive = workspace / '.deskbox-cutover'
    profile = args.home / 'AppData/Local/DeskBox'
    state_path = archive / 'move-journal.json'
    if args.mode == 'rollback':
        rollback(state_path)
        return
    config_path = args.home / '.desktop_app_boxes.json'
    layout = read(workspace / '.deskbox-preview/data/widget-layout.json')['layout']
    config = read(config_path)
    migration = plan(config, layout, args.home / 'DeskBoxFiles', archive,
                     [args.home / 'Desktop', args.home / '.desktop-assistant-shortcuts',
                      args.home.parent / 'Public/Desktop'], workspace)
    if args.mode == 'plan':
        write(archive / 'plan.json', migration)
    else:
        if (profile / 'data/settings.json').exists():
            raise FileExistsError('Existing production DeskBox profile; refusing to replace it.')
        archive.mkdir(exist_ok=True)
        shutil.copy2(config_path, archive / 'legacy-config.json')
        shutil.copytree(workspace / '.deskbox-preview/data', archive / 'preview-data')
        apply(migration, state_path)
        try:
            settings = read(workspace / '.deskbox-preview/data/settings.json')
            settings.update(autoStart=True, autoStartMode='Standard', autoStartDefaultApplied=True,
                            managedDropAction='Move', defaultManagedStorageRootPath=migration['storage'])
            layout['widgets'] = migration['widgets']
            layout['widgetTopologyLayouts'] = {}
            layout['activeWidgetTopologyKey'] = None
            write(profile / 'data/settings.json', settings)
            write(profile / 'data/widget-layout.json', {'schemaVersion': 1, 'layout': layout})
        except Exception:
            rollback(state_path)
            raise
    print(json.dumps({'sources': len(migration['moves']),
                      'archived': sum(m['archive'] for m in migration['moves']),
                      'visibleItems': sum(len(w['items']) for w in migration['widgets'])}))


if __name__ == '__main__':
    main()
