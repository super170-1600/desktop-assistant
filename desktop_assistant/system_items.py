import ctypes
import os


SYSTEM_ITEMS = [
    {
        "name": "此电脑",
        "path": "shell:MyComputerFolder",
        "kind": "shell",
        "icon": "computer",
        "clsid": "{20D04FE0-3AEA-1069-A2D8-08002B30309D}",
    },
    {
        "name": "回收站",
        "path": "shell:RecycleBinFolder",
        "kind": "shell",
        "icon": "trash",
        "clsid": "{645FF040-5081-101B-9F08-00AA002F954E}",
    },
    {
        "name": "控制面板",
        "path": "shell:ControlPanelFolder",
        "kind": "shell",
        "icon": "folder",
        "clsid": "{5399E694-6CE5-4D6C-8FCE-1D8870FDCBA0}",
    },
    {
        "name": "网络",
        "path": "shell:NetworkPlacesFolder",
        "kind": "shell",
        "icon": "network",
        "clsid": "{F02C1A0D-BE21-4350-88B0-7367FC96EF3C}",
    },
    {
        "name": "用户文件夹",
        "path": "shell:Profile",
        "kind": "shell",
        "icon": "folder",
        "clsid": "{59031A47-3F72-44A7-89C5-5595FE6B30EE}",
    },
]

DESKTOP_ICON_REGISTRY_PATHS = [
    r"Software\Microsoft\Windows\CurrentVersion\Explorer\HideDesktopIcons\NewStartPanel",
    r"Software\Microsoft\Windows\CurrentVersion\Explorer\HideDesktopIcons\ClassicStartMenu",
]


def system_item_by_path(path):
    for item in SYSTEM_ITEMS:
        if item["path"].casefold() == str(path).casefold():
            return item
    return None


def set_system_desktop_icon_hidden(path, hidden=True):
    item = system_item_by_path(path)
    clsid = item.get("clsid", "") if item else ""
    if not clsid or os.name != "nt":
        return False

    import winreg

    try:
        for key_path in DESKTOP_ICON_REGISTRY_PATHS:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, clsid, 0, winreg.REG_DWORD, 1 if hidden else 0)
        refresh_desktop()
        return True
    except OSError:
        return False


def system_desktop_icon_hidden(path):
    item = system_item_by_path(path)
    clsid = item.get("clsid", "") if item else ""
    if not clsid or os.name != "nt":
        return False

    import winreg

    for key_path in DESKTOP_ICON_REGISTRY_PATHS:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ) as key:
                value, _value_type = winreg.QueryValueEx(key, clsid)
                if int(value) == 1:
                    return True
        except OSError:
            continue

    return False


def refresh_desktop():
    if os.name != "nt":
        return

    try:
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    except (AttributeError, OSError):
        pass
