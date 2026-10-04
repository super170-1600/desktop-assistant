from pathlib import Path


def list_folder_entries(folder, limit=500):
    folder = Path(folder)
    if not folder.exists():
        raise FileNotFoundError(f"文件夹不存在：{folder}")
    if not folder.is_dir():
        raise NotADirectoryError(f"不是文件夹：{folder}")

    entries = []
    try:
        children = sorted(
            folder.iterdir(),
            key=lambda path: (not path.is_dir(), path.name.casefold()),
        )
    except OSError as error:
        raise OSError(f"无法读取文件夹：{folder}\n{error}") from error

    truncated = len(children) > limit
    for path in children[:limit]:
        try:
            is_dir = path.is_dir()
            size = None if is_dir else path.stat().st_size
        except OSError:
            is_dir = False
            size = None
        entries.append(
            {
                "name": path.name,
                "path": str(path),
                "is_dir": is_dir,
                "size": size,
            }
        )
    return entries, truncated


def format_file_size(size):
    if size is None:
        return ""
    units = ("B", "KB", "MB", "GB", "TB")
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
