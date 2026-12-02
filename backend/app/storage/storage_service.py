"""Thread-safe and process-safe local JSON storage service."""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union

from filelock import FileLock, Timeout

from app.config import STORAGE_DIR
from app.utils.helpers import utc_now

logger = logging.getLogger(__name__)

JSONData = Union[List[Any], Dict[str, Any]]

DEFAULT_FILE_CONTENTS: Dict[str, JSONData] = {
    "complaints.json": [],
    "departments.json": [],
    "recovery_actions.json": [],
    "feedback.json": [],
    "users.json": [],
    "sessions.json": [],
    "complaint_patterns.json": {
        "generated_at": None,
        "total_complaints_analyzed": 0,
        "clusters": [],
        "similarity_pairs": [],
        "embedding_cache": {},
    },
}


class StorageError(Exception):
    """Raised when local JSON storage encounters an unrecoverable error."""


class StorageRecordConditionError(StorageError):
    """Raised when a record exists but does not satisfy a guarded operation."""


class StorageService:
    """Manages safe reading and writing of local JSON files inside the project directory."""

    def __init__(self, storage_dir: Optional[Path] = None) -> None:
        self.storage_dir: Path = (storage_dir or STORAGE_DIR).resolve()
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.ensure_storage_files()

    def _resolve_path(self, filename: str) -> Path:
        safe_name = Path(filename).name
        if safe_name != filename or not safe_name.endswith(".json"):
            raise StorageError(f"Invalid storage filename: '{filename}'")
        return self.storage_dir / safe_name

    def _lock_for(self, target_path: Path) -> FileLock:
        lock_path = self.storage_dir / f".{target_path.name}.lock"
        return FileLock(str(lock_path), timeout=10)

    def ensure_storage_files(self) -> None:
        """Create any missing storage JSON files with safe default structures."""
        for filename, default_data in DEFAULT_FILE_CONTENTS.items():
            path = self.storage_dir / filename
            if not path.exists():
                self.write_json(filename, default_data)

    def _default_for(self, filename: str) -> JSONData:
        default = DEFAULT_FILE_CONTENTS.get(filename, [])
        return json.loads(json.dumps(default))

    def read_json(self, filename: str) -> JSONData:
        """Safely read JSON from disk, creating or recovering invalid files if necessary."""
        target = self._resolve_path(filename)
        lock = self._lock_for(target)
        try:
            with lock:
                if not target.exists():
                    default_data = self._default_for(target.name)
                    self._atomic_write(target, default_data)
                    return default_data

                raw = target.read_text(encoding="utf-8").strip()
                if not raw:
                    default_data = self._default_for(target.name)
                    self._atomic_write(target, default_data)
                    return default_data

                try:
                    return json.loads(raw)
                except json.JSONDecodeError as exc:
                    ts = utc_now().strftime("%Y%m%d%H%M%S")
                    backup = target.with_name(f"{target.stem}.corrupt.{ts}.json")
                    shutil.copy2(target, backup)
                    logger.warning(
                        "Invalid JSON detected in %s (%s). Backed up to %s and reset to default.",
                        target.name,
                        exc,
                        backup.name,
                    )
                    default_data = self._default_for(target.name)
                    self._atomic_write(target, default_data)
                    return default_data
        except Timeout as exc:
            raise StorageError(f"Timed out waiting for lock on {target.name}") from exc
        except OSError as exc:
            raise StorageError(f"Failed to read {target.name}: {exc}") from exc

    def _atomic_write(self, target: Path, data: JSONData) -> None:
        """Write JSON to a temporary file in the same directory and atomically replace target."""
        target.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(data, indent=2, ensure_ascii=False)
        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(target.parent),
                prefix=f".{target.stem}_",
                suffix=".tmp",
                delete=False,
            ) as tmp_file:
                tmp_path = Path(tmp_file.name)
                tmp_file.write(serialized)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())
            os.replace(tmp_path, target)
        except Exception:
            if tmp_path and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            raise

    def write_json(self, filename: str, data: JSONData) -> None:
        """Safely write JSON data to a storage file with locking and atomic replacement."""
        target = self._resolve_path(filename)
        lock = self._lock_for(target)
        try:
            with lock:
                self._atomic_write(target, data)
        except Timeout as exc:
            raise StorageError(f"Timed out waiting for write lock on {target.name}") from exc
        except (OSError, TypeError, ValueError) as exc:
            raise StorageError(f"Failed to write {target.name}: {exc}") from exc

    def get_all_records(self, filename: str) -> List[Dict[str, Any]]:
        """Return all records from a list-based JSON storage file."""
        data = self.read_json(filename)
        if not isinstance(data, list):
            raise StorageError(f"Storage file '{filename}' does not contain a JSON list.")
        return data

    def get_record_by_id(
        self,
        filename: str,
        record_id: str,
        id_field: str = "complaint_id",
    ) -> Optional[Dict[str, Any]]:
        """Find a single record by its identifier field."""
        records = self.get_all_records(filename)
        for record in records:
            if isinstance(record, dict) and record.get(id_field) == record_id:
                return record
        return None

    def add_record(
        self,
        filename: str,
        record: Dict[str, Any],
        id_field: str = "complaint_id",
    ) -> Dict[str, Any]:
        """Append a record atomically, preventing duplicate IDs when id_field is present."""
        target = self._resolve_path(filename)
        lock = self._lock_for(target)
        try:
            with lock:
                if target.exists():
                    raw = target.read_text(encoding="utf-8").strip()
                    records = json.loads(raw) if raw else []
                else:
                    records = []
                if not isinstance(records, list):
                    raise StorageError(f"Storage file '{filename}' must hold a list.")

                new_id = record.get(id_field)
                if new_id and any(r.get(id_field) == new_id for r in records if isinstance(r, dict)):
                    raise StorageError(
                        f"Record with {id_field}='{new_id}' already exists in {filename}."
                    )

                records.append(record)
                self._atomic_write(target, records)
                return record
        except Timeout as exc:
            raise StorageError(f"Timed out waiting for lock on {target.name}") from exc
        except json.JSONDecodeError as exc:
            raise StorageError(f"Corrupted JSON in {target.name}: {exc}") from exc

    def update_record(
        self,
        filename: str,
        record_id: str,
        updates: Dict[str, Any],
        id_field: str = "complaint_id",
    ) -> Optional[Dict[str, Any]]:
        """Update a record by ID atomically and return the updated record (or None if missing)."""
        target = self._resolve_path(filename)
        lock = self._lock_for(target)
        try:
            with lock:
                if not target.exists():
                    return None
                raw = target.read_text(encoding="utf-8").strip()
                records = json.loads(raw) if raw else []
                if not isinstance(records, list):
                    raise StorageError(f"Storage file '{filename}' must hold a list.")

                for idx, record in enumerate(records):
                    if isinstance(record, dict) and record.get(id_field) == record_id:
                        updated = {**record, **updates}
                        records[idx] = updated
                        self._atomic_write(target, records)
                        return updated
                return None
        except Timeout as exc:
            raise StorageError(f"Timed out waiting for lock on {target.name}") from exc
        except json.JSONDecodeError as exc:
            raise StorageError(f"Corrupted JSON in {target.name}: {exc}") from exc


    def delete_record(
        self,
        filename: str,
        record_id: str,
        id_field: str = "complaint_id",
        condition: Optional[Callable[[Dict[str, Any]], bool]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Delete a record under lock, optionally enforcing a condition atomically."""
        target = self._resolve_path(filename)
        lock = self._lock_for(target)
        try:
            with lock:
                if not target.exists():
                    return None
                raw = target.read_text(encoding="utf-8").strip()
                records = json.loads(raw) if raw else []
                if not isinstance(records, list):
                    raise StorageError(f"Storage file '{filename}' must hold a list.")

                for idx, record in enumerate(records):
                    if not isinstance(record, dict) or record.get(id_field) != record_id:
                        continue
                    if condition is not None and not condition(record):
                        raise StorageRecordConditionError(
                            f"Record '{record_id}' does not satisfy the delete condition."
                        )
                    deleted = records.pop(idx)
                    self._atomic_write(target, records)
                    return deleted
                return None
        except Timeout as exc:
            raise StorageError(f"Timed out waiting for lock on {target.name}") from exc
        except json.JSONDecodeError as exc:
            raise StorageError(f"Corrupted JSON in {target.name}: {exc}") from exc
        except OSError as exc:
            raise StorageError(f"Failed to delete record from {target.name}: {exc}") from exc


# Default singleton storage service
_default_storage: Optional[StorageService] = None


def get_storage_service() -> StorageService:
    """Return the singleton StorageService instance."""
    global _default_storage
    if _default_storage is None:
        _default_storage = StorageService()
    return _default_storage


def set_storage_service(service: StorageService) -> None:
    """Override the singleton StorageService (useful for testing)."""
    global _default_storage
    _default_storage = service


def read_json(filename: str) -> JSONData:
    return get_storage_service().read_json(filename)


def write_json(filename: str, data: JSONData) -> None:
    get_storage_service().write_json(filename, data)


def add_record(
    filename: str,
    record: Dict[str, Any],
    id_field: str = "complaint_id",
) -> Dict[str, Any]:
    return get_storage_service().add_record(filename, record, id_field=id_field)


def update_record(
    filename: str,
    record_id: str,
    updates: Dict[str, Any],
    id_field: str = "complaint_id",
) -> Optional[Dict[str, Any]]:
    return get_storage_service().update_record(
        filename, record_id, updates, id_field=id_field
    )


def get_record_by_id(
    filename: str,
    record_id: str,
    id_field: str = "complaint_id",
) -> Optional[Dict[str, Any]]:
    return get_storage_service().get_record_by_id(
        filename, record_id, id_field=id_field
    )


def get_all_records(filename: str) -> List[Dict[str, Any]]:
    return get_storage_service().get_all_records(filename)
