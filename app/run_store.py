"""Run metadata store: maps run_id -> report / approval status, persisted as JSON."""
from __future__ import annotations

import json
import threading
from pathlib import Path

from . import config

_lock = threading.Lock()


def _path() -> Path:
    return Path(config.RUNS_PATH)


def _read_all() -> dict:
    path = _path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_all(data: dict) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def create_run(record: dict) -> dict:
    with _lock:
        data = _read_all()
        data[record["run_id"]] = record
        _write_all(data)
    return record


def get_run(run_id: str) -> dict | None:
    with _lock:
        return _read_all().get(run_id)


def update_run(run_id: str, **fields) -> dict | None:
    with _lock:
        data = _read_all()
        record = data.get(run_id)
        if record is None:
            return None
        record.update(fields)
        data[run_id] = record
        _write_all(data)
        return record


def clear_all() -> None:
    """测试用：清空所有运行记录。"""
    with _lock:
        _write_all({})
