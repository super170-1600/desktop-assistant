import hashlib
import json
import os
import shutil
import stat
import uuid
from datetime import datetime
from pathlib import Path


class OperationCancelled(Exception):
    def __init__(self, operation=None):
        super().__init__("操作已取消")
        self.operation = operation


def path_signature(path):
    path = Path(path)
    if path.is_file():
        digest = hashlib.sha256()
        with open(path, "rb") as file:
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(chunk)
        return {"files": 1, "bytes": path.stat().st_size, "sha256": digest.hexdigest()}

    files = 0
    total_bytes = 0
    digest = hashlib.sha256()
    for root, _dirs, filenames in os.walk(path):
        root_path = Path(root)
        for filename in sorted(filenames, key=str.casefold):
            file_path = root_path / filename
            relative_path = file_path.relative_to(path).as_posix()
            digest.update(relative_path.encode("utf-8", errors="surrogatepass"))
            files += 1
            total_bytes += file_path.stat().st_size
            with open(file_path, "rb") as file:
                for chunk in iter(lambda: file.read(1024 * 1024), b""):
                    digest.update(chunk)
    return {"files": files, "bytes": total_bytes, "sha256": digest.hexdigest()}


class FileOperationJournal:
    def __init__(self, path):
        self.path = Path(path)

    def append(self, operation):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as file:
            file.write(json.dumps(operation, ensure_ascii=False) + "\n")
            file.flush()
            os.fsync(file.fileno())

    def recent(self, limit=100):
        if not self.path.exists():
            return []
        operations = []
        try:
            with open(self.path, "r", encoding="utf-8") as file:
                for line in file:
                    try:
                        operations.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        except OSError:
            return []
        return operations[-limit:]

    def latest_states(self):
        states = {}
        for operation in self.recent(limit=1000):
            operation_id = operation.get("id")
            if operation_id:
                states[operation_id] = operation
        return list(states.values())

    def incomplete(self):
        return [
            operation
            for operation in self.latest_states()
            if operation.get("status") in {"started", "committed"}
        ]


class FileTransactionService:
    def __init__(self, journal=None):
        self.journal = journal

    def transfer(self, source, target, move=True, cancel_check=None, progress=None):
        source = Path(source)
        target = Path(target)
        if not source.exists():
            raise FileNotFoundError(source)
        if target.exists():
            raise FileExistsError(target)

        operation = {
            "id": uuid.uuid4().hex,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "kind": "move" if move else "copy",
            "source": str(source),
            "target": str(target),
            "status": "started",
        }
        self._record(operation)

        target.parent.mkdir(parents=True, exist_ok=True)
        staging = target.parent / f".desktop-assistant-tmp-{operation['id']}"
        try:
            self._raise_if_cancelled(cancel_check)
            self._copy(source, staging, cancel_check, progress)
            operation["signature"] = path_signature(staging)
            if operation["signature"] != path_signature(source):
                raise OSError("文件完整性校验失败")

            self._raise_if_cancelled(cancel_check)
            os.replace(staging, target)
            operation["status"] = "committed"
            self._record(operation)

            if move:
                self._raise_if_cancelled(cancel_check)
                self._remove(source)
                operation["status"] = "completed"
            else:
                operation["status"] = "completed"
            self._record(operation)
            return operation
        except OperationCancelled:
            if staging.exists():
                self._remove(staging)
            if target.exists():
                if source.exists():
                    operation["kind"] = "copy"
                operation["status"] = "committed"
                operation["message"] = "操作取消时目标已提交，源文件仍保留"
            else:
                operation["status"] = "cancelled"
            self._record(operation)
            raise OperationCancelled(dict(operation))
        except Exception as error:
            if staging.exists():
                self._remove(staging)
            operation["status"] = "failed"
            operation["message"] = str(error)
            self._record(operation)
            raise

    def reconcile_incomplete(self):
        if not self.journal:
            return []

        reconciled = []
        for pending in self.journal.incomplete():
            operation = dict(pending)
            source_text = str(operation.get("source", "")).strip()
            target_text = str(operation.get("target", "")).strip()
            if not source_text or not target_text:
                operation["status"] = "failed"
                operation["message"] = "启动检查发现操作日志路径不完整"
                self._record(operation)
                reconciled.append(operation)
                continue
            source = Path(source_text)
            target = Path(target_text)
            staging = target.parent / f".desktop-assistant-tmp-{operation.get('id', '')}"

            if target.exists():
                operation["signature"] = path_signature(target)
                if operation.get("kind") == "move" and source.exists():
                    operation["kind"] = "copy"
                    operation["message"] = "启动检查发现源和目标都存在，已按安全副本保留"
                else:
                    operation["message"] = "启动检查已确认目标文件完整存在"
                operation["status"] = "completed"
            else:
                if staging.exists():
                    self._remove(staging)
                operation["status"] = "cancelled"
                operation["message"] = "启动检查未发现已提交目标，已清理临时副本"

            self._record(operation)
            reconciled.append(operation)
        return reconciled

    def undo(self, operation):
        operation = dict(operation)
        self.validate_undo(operation)
        source = Path(operation["source"])
        target = Path(operation["target"])
        kind = operation.get("kind")
        signature = operation.get("signature")

        if kind == "move":
            if source.exists() and not target.exists():
                return True
            reverse = self.transfer(target, source, move=True)
            reverse["undo_of"] = operation.get("id", "")
            self._record(reverse)
            return True

        if kind == "copy":
            if not target.exists():
                return True
            self._remove(target)
            undo_record = {
                "id": uuid.uuid4().hex,
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "kind": "undo_copy",
                "source": str(source),
                "target": str(target),
                "status": "completed",
                "undo_of": operation.get("id", ""),
            }
            self._record(undo_record)
            return True

        raise ValueError(f"不支持撤销的操作类型：{kind}")

    def validate_undo(self, operation):
        source = Path(operation["source"])
        target = Path(operation["target"])
        kind = operation.get("kind")
        signature = operation.get("signature")

        if kind == "move":
            if source.exists():
                if target.exists():
                    raise FileExistsError(f"原位置和目标位置都存在，无法安全撤销：{source}")
                return True
            if not target.exists():
                raise FileNotFoundError(target)
            if signature and path_signature(target) != signature:
                raise OSError(f"目标内容已变化，无法安全撤销：{target}")
            return True

        if kind == "copy":
            if not target.exists():
                return True
            if signature and path_signature(target) != signature:
                raise OSError(f"复制目标内容已变化，无法安全撤销：{target}")
            return True

        raise ValueError(f"不支持撤销的操作类型：{kind}")

    def _copy(self, source, target, cancel_check, progress):
        if source.is_dir():
            target.mkdir(parents=True)
            for root, dirs, files in os.walk(source):
                self._raise_if_cancelled(cancel_check)
                root_path = Path(root)
                target_root = target / root_path.relative_to(source)
                target_root.mkdir(parents=True, exist_ok=True)
                for directory in dirs:
                    (target_root / directory).mkdir(parents=True, exist_ok=True)
                for filename in files:
                    self._raise_if_cancelled(cancel_check)
                    source_file = root_path / filename
                    target_file = target_root / filename
                    if progress:
                        progress(source_file)
                    shutil.copyfile(source_file, target_file)
                    self._sync_file(target_file)
                    shutil.copystat(source_file, target_file)
            return

        if progress:
            progress(source)
        shutil.copyfile(source, target)
        self._sync_file(target)
        shutil.copystat(source, target)

    @staticmethod
    def _remove(path):
        path = Path(path)
        if path.is_dir():
            def make_writable_and_retry(function, target, _error):
                os.chmod(target, stat.S_IWRITE)
                function(target)

            shutil.rmtree(path, onerror=make_writable_and_retry)
        elif path.exists():
            os.chmod(path, stat.S_IWRITE)
            path.unlink()

    @staticmethod
    def _raise_if_cancelled(cancel_check):
        if cancel_check and cancel_check():
            raise OperationCancelled()

    @staticmethod
    def _sync_file(path):
        with open(path, "r+b") as file:
            os.fsync(file.fileno())

    def _record(self, operation):
        if self.journal:
            self.journal.append(dict(operation))
