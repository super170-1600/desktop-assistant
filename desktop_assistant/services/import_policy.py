import os
from pathlib import Path

from desktop_assistant.storage import APP_ROOT, is_inside_folder


LARGE_DIRECTORY_FILE_LIMIT = 5000
LARGE_DIRECTORY_SIZE_LIMIT = 2 * 1024 * 1024 * 1024


def protected_windows_roots():
    if os.name != "nt":
        return []

    candidates = [
        os.environ.get("WINDIR"),
        os.environ.get("ProgramFiles"),
        os.environ.get("ProgramFiles(x86)"),
        os.environ.get("ProgramData"),
    ]
    return [Path(path) for path in candidates if path]


def has_system_attribute(path):
    try:
        attributes = getattr(Path(path).stat(), "st_file_attributes", 0)
    except OSError:
        return False
    return bool(attributes & 0x4)


def directory_exceeds_limits(
    folder,
    file_limit=LARGE_DIRECTORY_FILE_LIMIT,
    size_limit=LARGE_DIRECTORY_SIZE_LIMIT,
):
    file_count = 0
    total_size = 0
    try:
        for root, directories, files in os.walk(str(folder), followlinks=False):
            directories[:] = [
                name for name in directories if not (Path(root) / name).is_symlink()
            ]
            for name in files:
                file_count += 1
                if file_count > file_limit:
                    return True
                try:
                    total_size += (Path(root) / name).stat().st_size
                except OSError:
                    return True
                if total_size > size_limit:
                    return True
    except OSError:
        return True
    return False


def reference_reason(
    source,
    *,
    app_root=APP_ROOT,
    system_roots=None,
    file_limit=LARGE_DIRECTORY_FILE_LIMIT,
    size_limit=LARGE_DIRECTORY_SIZE_LIMIT,
):
    source = Path(source)

    if source.is_symlink():
        return "链接或联接点"

    if is_inside_folder(app_root, source) or is_inside_folder(source, app_root):
        return "包含桌面助手自身文件"

    roots = protected_windows_roots() if system_roots is None else system_roots
    if any(is_inside_folder(source, root) for root in roots):
        return "Windows 系统或程序目录"

    if has_system_attribute(source):
        return "带有系统属性"

    if source.is_dir() and directory_exceeds_limits(source, file_limit, size_limit):
        return f"目录超过 {file_limit} 个文件或 2 GB"

    return None
