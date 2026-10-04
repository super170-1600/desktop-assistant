import ctypes
import os
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


INVALID_NAME_CHARS = set('<>:"/\\|?*')
RESERVED_DEVICE_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{index}" for index in range(1, 10)),
    *(f"LPT{index}" for index in range(1, 10)),
}


@dataclass
class ShellFileResult:
    ok: bool
    operation_type: str
    source_path: str = ""
    destination_path: str = ""
    error_message: str = ""
    error_code: str = ""
    internal_error: str = ""


class ShellFileService:
    FO_DELETE = 0x0003
    FOF_ALLOWUNDO = 0x0040
    FOF_NOCONFIRMATION = 0x0010
    FOF_NOERRORUI = 0x0400
    FOF_SILENT = 0x0004

    def __init__(self, opener=None, process_launcher=None, shell_file_operation=None):
        self.opener = opener or getattr(os, "startfile", self._unsupported_open)
        self.process_launcher = process_launcher or subprocess.Popen
        self.shell_file_operation = shell_file_operation or self._shell_file_operation

    def _unsupported_open(self, path):
        raise OSError(f"当前平台不支持系统打开：{path}")

    def open_path(self, path):
        path_text = str(path)
        if path_text.casefold().startswith("shell:"):
            try:
                self.opener(path_text)
                return ShellFileResult(True, "open", source_path=path_text)
            except OSError as error:
                return self._failure("open", path_text, "shell_open_failed", self._os_error_message(error, "无法打开该项目。"), error)

        source = Path(path)
        if not source.exists():
            return self._failure("open", source, "not_found", "文件或文件夹已不存在。")

        try:
            self.opener(str(source))
            return ShellFileResult(True, "open", source_path=str(source))
        except PermissionError as error:
            return self._failure("open", source, "permission_denied", "没有权限打开该项目。", error)
        except OSError as error:
            return self._failure("open", source, "shell_open_failed", self._os_error_message(error, "无法打开该项目。"), error)

    def reveal_in_explorer(self, path):
        source = Path(path)
        if not source.exists():
            return self._failure("reveal", source, "not_found", "文件或文件夹已不存在，无法在资源管理器中定位。")

        try:
            if os.name == "nt":
                self.process_launcher(["explorer.exe", f"/select,{str(source)}"])
            else:
                self.opener(str(source if source.is_dir() else source.parent))
            return ShellFileResult(True, "reveal", source_path=str(source))
        except PermissionError as error:
            return self._failure("reveal", source, "permission_denied", "没有权限定位该项目。", error)
        except OSError as error:
            return self._failure("reveal", source, "shell_reveal_failed", self._os_error_message(error, "无法在资源管理器中定位该项目。"), error)

    def validate_new_name(self, name):
        text = str(name or "")
        if not text or not text.strip():
            return False, "名称不能为空。"
        if text != text.strip():
            return False, "名称开头或结尾不能包含空格。"
        if text.endswith("."):
            return False, "名称不能以点结尾。"
        if text in {".", ".."}:
            return False, "名称不能是 . 或 ..。"
        if any(char in INVALID_NAME_CHARS for char in text):
            return False, '名称不能包含 < > : " / \\ | ? *。'
        stem = text.split(".", 1)[0].casefold()
        if stem.upper() in RESERVED_DEVICE_NAMES:
            return False, "名称不能使用 Windows 保留设备名。"
        return True, ""

    def rename_path(self, path, new_name):
        source = Path(path)
        if not source.exists():
            return self._failure("rename", source, "not_found", "文件或文件夹已不存在，无法重命名。")

        valid, message = self.validate_new_name(new_name)
        if not valid:
            return self._failure("rename", source, "invalid_name", message)

        if source.name == new_name:
            return ShellFileResult(True, "rename", source_path=str(source), destination_path=str(source))

        target = source.with_name(new_name)
        if target.exists() and str(target).casefold() != str(source).casefold():
            return self._failure("rename", source, "target_exists", "同一目录下已存在同名文件或文件夹。")

        try:
            source.rename(target)
            return ShellFileResult(True, "rename", source_path=str(source), destination_path=str(target))
        except PermissionError as error:
            return self._failure("rename", source, "permission_denied", "没有权限重命名该项目。", error)
        except FileExistsError as error:
            return self._failure("rename", source, "target_exists", "同一目录下已存在同名文件或文件夹。", error)
        except OSError as error:
            return self._failure("rename", source, "rename_failed", self._os_error_message(error, "重命名失败。"), error)

    def resolve_destination_conflict(self, source, destination_directory):
        source = Path(source)
        destination_directory = Path(destination_directory)
        target = destination_directory / source.name
        if not target.exists():
            return ShellFileResult(True, "resolve_conflict", source_path=str(source), destination_path=str(target))
        if source.is_dir():
            return self._failure(
                "resolve_conflict",
                source,
                "folder_target_exists",
                "目标目录中已存在同名文件夹。为避免合并或覆盖，请选择其他目录或先重命名。",
            )

        stem = source.stem
        suffix = source.suffix
        for index in range(1, 1000):
            candidate = destination_directory / f"{stem} ({index}){suffix}"
            if not candidate.exists():
                return ShellFileResult(True, "resolve_conflict", source_path=str(source), destination_path=str(candidate))
        return self._failure("resolve_conflict", source, "target_exists", "无法生成安全的新文件名。")

    def move_out(self, path, destination_directory):
        source = Path(path)
        destination_directory = Path(destination_directory)
        if not source.exists():
            return self._failure("move_out", source, "not_found", "文件或文件夹已不存在，无法移出。")
        if not destination_directory.exists() or not destination_directory.is_dir():
            return self._failure("move_out", source, "invalid_destination", "目标目录不存在或不可用。")

        conflict = self.resolve_destination_conflict(source, destination_directory)
        if not conflict.ok:
            return ShellFileResult(False, "move_out", str(source), "", conflict.error_message, conflict.error_code)

        target = Path(conflict.destination_path)
        try:
            shutil.move(str(source), str(target))
            return ShellFileResult(True, "move_out", source_path=str(source), destination_path=str(target))
        except PermissionError as error:
            return self._failure("move_out", source, "permission_denied", "没有权限移动该项目。", error)
        except OSError as error:
            return self._failure("move_out", source, "move_failed", self._os_error_message(error, "移出失败。"), error)

    def move_to_recycle_bin(self, path):
        source = Path(path)
        if not source.exists():
            return self._failure("recycle", source, "not_found", "文件或文件夹已不存在，无法移入回收站。")
        if os.name != "nt":
            return self._failure("recycle", source, "unsupported_recycle_bin", "当前位置无法使用 Windows 回收站，文件没有被删除。")

        try:
            code = self.shell_file_operation(source)
        except PermissionError as error:
            return self._failure("recycle", source, "permission_denied", "没有权限将该项目移入回收站。", error)
        except OSError as error:
            return self._failure("recycle", source, "recycle_failed", self._os_error_message(error, "无法将该项目移入回收站。"), error)

        if code:
            return self._failure("recycle", source, f"shell_error_{code}", "Windows 回收站操作失败，文件没有被删除。")
        return ShellFileResult(True, "recycle", source_path=str(source))

    def journal_entry(self, result, box_id="", item_id=""):
        return {
            "id": uuid.uuid4().hex,
            "operation_id": uuid.uuid4().hex,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "kind": result.operation_type,
            "operation_type": result.operation_type,
            "source": result.source_path,
            "source_path": result.source_path,
            "target": result.destination_path,
            "destination_path": result.destination_path,
            "box_id": box_id,
            "item_id": item_id,
            "status": "completed" if result.ok else "failed",
            "success": result.ok,
            "error_code": result.error_code,
            "message": result.error_message,
            "error_message": result.error_message,
        }

    def _shell_file_operation(self, path):
        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [
                ("hwnd", ctypes.c_void_p),
                ("wFunc", ctypes.c_uint),
                ("pFrom", ctypes.c_wchar_p),
                ("pTo", ctypes.c_wchar_p),
                ("fFlags", ctypes.c_ushort),
                ("fAnyOperationsAborted", ctypes.c_bool),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", ctypes.c_wchar_p),
            ]

        encoded_path = str(path) + "\0\0"
        operation = SHFILEOPSTRUCTW()
        operation.wFunc = self.FO_DELETE
        operation.pFrom = encoded_path
        operation.fFlags = self.FOF_ALLOWUNDO | self.FOF_NOCONFIRMATION | self.FOF_NOERRORUI | self.FOF_SILENT
        result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation))
        if operation.fAnyOperationsAborted:
            return 1223
        return result

    def _failure(self, operation_type, source, error_code, message, error=None):
        return ShellFileResult(
            False,
            operation_type,
            source_path=str(source) if source else "",
            error_message=message,
            error_code=error_code,
            internal_error=f"{type(error).__name__}: {error}" if error else "",
        )

    def _os_error_message(self, error, fallback):
        winerror = getattr(error, "winerror", None)
        errno = getattr(error, "errno", None)
        if winerror == 2 or errno == 2:
            return "文件或文件夹已不存在。"
        if winerror == 5 or errno == 13:
            return "没有权限执行该操作。"
        if winerror in {32, 33}:
            return "文件正在被其他程序占用。"
        if winerror == 206 or errno == 36:
            return "路径过长，Windows 无法处理该操作。"
        if winerror == 112:
            return "目标磁盘空间不足。"
        return fallback
