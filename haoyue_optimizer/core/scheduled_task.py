from __future__ import annotations

import csv
import io
import subprocess
from dataclasses import dataclass
from typing import Any

_DISABLED_STATES = {"disabled", "已禁用", "已停用", "停用"}


def _decode_output(data: bytes) -> str:
    """Decode schtasks output: UTF-8 first, then the locale ANSI code page."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("mbcs")
    except (LookupError, UnicodeDecodeError):
        return data.decode("latin-1", errors="replace")


class FakeScheduledTaskBackend:
    def __init__(self):
        self.tasks: dict[str, dict[str, Any]] = {}

    def add_task(self, path: str, enabled: bool) -> None:
        self.tasks[path] = {"exists": True, "enabled": enabled}

    def get(self, path: str) -> dict[str, Any] | None:
        task = self.tasks.get(path)
        return dict(task) if task is not None else None

    def set_enabled(self, path: str, enabled: bool) -> None:
        if path in self.tasks:
            self.tasks[path]["enabled"] = enabled


class WindowsScheduledTaskBackend:
    def get(self, path: str) -> dict[str, Any] | None:
        try:
            result = subprocess.run(
                ["schtasks", "/Query", "/TN", path, "/FO", "CSV", "/NH"],
                capture_output=True,
            )
        except FileNotFoundError:
            return None
        if result.returncode != 0:
            return None
        text = _decode_output(result.stdout)
        for row in csv.reader(io.StringIO(text)):
            if len(row) >= 3:
                status = row[2].strip().lower()
                return {"exists": True, "enabled": status not in _DISABLED_STATES}
        return {"exists": True, "enabled": True}

    def set_enabled(self, path: str, enabled: bool) -> None:
        state = "/ENABLE" if enabled else "/DISABLE"
        result = subprocess.run(
            ["schtasks", "/Change", "/TN", path, state],
            capture_output=True,
        )
        if result.returncode != 0:
            raise subprocess.CalledProcessError(
                result.returncode,
                result.args,
                output=_decode_output(result.stdout),
                stderr=_decode_output(result.stderr),
            )


@dataclass(frozen=True)
class ScheduledTaskSetEnabledAction:
    path: str
    enabled: bool

    @property
    def action_id(self) -> str:
        return f"scheduled_task:{self.path}:enabled"

    @property
    def action_type(self) -> str:
        return "scheduled_task_enabled"

    @property
    def target(self) -> str:
        return self.path

    def current(self, backend) -> dict[str, Any]:
        current = backend.get(self.path)
        if current is None:
            return {"exists": False, "enabled": None}
        return current

    def desired(self) -> dict[str, Any]:
        return {"exists": True, "enabled": self.enabled}

    def apply(self, backend) -> dict[str, Any]:
        before = self.current(backend)
        if not before.get("exists"):
            return {"action_id": self.action_id, "action_type": self.action_type, "target": self.target, "before": before, "after": before}
        backend.set_enabled(self.path, self.enabled)
        after = self.current(backend)
        return {"action_id": self.action_id, "action_type": self.action_type, "target": self.target, "before": before, "after": after}

    def verify(self, backend) -> dict[str, Any]:
        current = self.current(backend)
        if not current.get("exists"):
            return {"status": "skipped", "current": current, "expected": self.desired()}
        passed = current.get("enabled") == self.enabled
        return {"status": "passed" if passed else "failed", "current": current, "expected": self.desired()}

    def rollback(self, backend, before: dict[str, Any]) -> None:
        if not before.get("exists"):
            return
        backend.set_enabled(self.path, before["enabled"])
