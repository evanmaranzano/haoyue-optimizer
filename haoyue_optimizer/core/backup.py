from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from haoyue_optimizer.core import value_codec

_ORDERED_BACKUP_NAME = re.compile(
    r"^\d{8}-\d{6}-(?P<order>\d+)-[0-9a-fA-F]{8}\.json$"
)
_ORDER_LOCK = threading.Lock()
_last_order_ns = 0


def _next_order_ns() -> int:
    """Return a strictly increasing write-order token for new backup names."""
    global _last_order_ns
    with _ORDER_LOCK:
        _last_order_ns = max(time.time_ns(), _last_order_ns + 1)
        return _last_order_ns


def _backup_sort_key(path: Path) -> tuple[int, int, str]:
    stat = path.stat()
    match = _ORDERED_BACKUP_NAME.match(path.name)
    if match:
        # New backups carry the write-order token in the filename; it wins
        # over mtime so equal or skewed mtimes cannot pick an earlier backup.
        return (int(match.group("order")), stat.st_mtime_ns, path.name)
    # Legacy names carry no write-order token; keep mtime as the primary key,
    # then use the name as a deterministic tie-breaker for equal mtimes.
    return (stat.st_mtime_ns, stat.st_mtime_ns, path.name)


def backup_root() -> Path:
    return Path.home() / "AppData" / "Local" / "HY_Optimizer" / "backups"


def _json_default(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        return value_codec.encode_bytes(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    """Write text to a sibling temp file, fsync it, then atomically replace the target."""
    tmp = path.with_name(f"{path.name}.tmp-{uuid4().hex[:8]}")
    try:
        with open(tmp, "w", encoding=encoding, newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def write_backup(backup: dict[str, Any], backup_dir: Path | None = None) -> Path:
    root = backup_dir or backup_root()
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = root / f"{stamp}-{_next_order_ns()}-{uuid4().hex[:8]}.json"
    _atomic_write_text(
        path,
        json.dumps(backup, ensure_ascii=False, indent=2, default=_json_default),
    )
    return path


def list_backups(backup_dir: Path | None = None) -> list[Path]:
    """Return backup JSON paths ordered from oldest to newest."""
    root = backup_dir or backup_root()
    if not root.exists():
        return []
    return sorted(root.glob("*.json"), key=_backup_sort_key)


def latest_backup(backup_dir: Path | None = None) -> Path | None:
    files = list_backups(backup_dir)
    return files[-1] if files else None


def read_backup(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))
