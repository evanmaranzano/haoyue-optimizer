from __future__ import annotations

import subprocess
from dataclasses import dataclass
from typing import Any

from haoyue_optimizer.core.compat import (
    OPTIONAL_SERVICES_MAY_NOT_EXIST,
    STORE_SAFE_PROTECTED_SERVICES,
    decode_output,
    is_service_disabled,
)

_START_TYPE_TO_SC = {
    "boot": "boot",
    "system": "system",
    "auto": "auto",
    "manual": "demand",
    "disabled": "disabled",
}
_START_TO_REG = {"boot": 0, "system": 1, "auto": 2, "manual": 3, "disabled": 4}
_REG_TO_START = {value: key for key, value in _START_TO_REG.items()}
_STORE_SAFE_PROTECTED_SERVICE_KEYS = {name.casefold() for name in STORE_SAFE_PROTECTED_SERVICES}
_OPTIONAL_SERVICE_KEYS = {name.casefold() for name in OPTIONAL_SERVICES_MAY_NOT_EXIST}


_ERROR_SERVICE_ALREADY_RUNNING = 1056
_ERROR_SERVICE_NOT_ACTIVE = 1062


class ServiceNotModifiable(Exception):
    """Raised when a service cannot be modified (e.g. wscsvc with Tamper Protection)."""


class ServiceCommandError(RuntimeError):
    """Raised when sc start/stop fails or cannot be confirmed as an idempotent no-op."""


class FakeServiceBackend:
    def __init__(self):
        self.services: dict[str, dict[str, Any]] = {}

    def add_service(self, name: str, start_type: str, running: bool) -> None:
        self.services[name] = {"exists": True, "start_type": start_type, "running": running}

    def get(self, name: str) -> dict[str, Any] | None:
        value = self.services.get(name)
        return dict(value) if value is not None else None

    def set_start_type(self, name: str, start_type: str) -> None:
        if name in self.services:
            self.services[name]["start_type"] = start_type

    def stop(self, name: str) -> None:
        if name in self.services:
            self.services[name]["running"] = False

    def start(self, name: str) -> None:
        if name in self.services:
            self.services[name]["running"] = True


class WindowsServiceBackend:
    def get(self, name: str) -> dict[str, Any] | None:
        from haoyue_optimizer.core.registry import WindowsRegistryBackend

        reg = WindowsRegistryBackend()
        try:
            start = reg.read("HKLM", rf"SYSTEM\CurrentControlSet\Services\{name}", "Start")
        except OSError:
            return None
        if start is None:
            return None
        running = _query_running(name)
        return {"exists": True, "start_type": _REG_TO_START.get(start["value"], "unknown"), "running": running}

    def set_start_type(self, name: str, start_type: str) -> None:
        mode = _START_TYPE_TO_SC[start_type]
        try:
            subprocess.run(["sc", "config", name, "start=", mode], check=True, capture_output=True)
        except subprocess.CalledProcessError:
            import winreg
            reg_val = _START_TO_REG[start_type]
            _W64 = getattr(winreg, "KEY_WOW64_64KEY", 0)
            try:
                with winreg.CreateKeyEx(
                    winreg.HKEY_LOCAL_MACHINE,
                    rf"SYSTEM\CurrentControlSet\Services\{name}",
                    0,
                    winreg.KEY_WRITE | _W64,
                ) as key:
                    winreg.SetValueEx(key, "Start", 0, winreg.REG_DWORD, reg_val)
            except OSError:
                raise ServiceNotModifiable(f"{name}: sc config and registry write both denied")

    def stop(self, name: str) -> None:
        result = subprocess.run(["sc", "stop", name], capture_output=True)
        if result.returncode == 0:
            return
        if result.returncode == _ERROR_SERVICE_NOT_ACTIVE:
            _confirm_idempotent("stop", name, result, expected_state="stopped")
            return
        raise ServiceCommandError(_format_sc_failure("stop", name, result))

    def start(self, name: str) -> None:
        result = subprocess.run(["sc", "start", name], capture_output=True)
        if result.returncode == 0:
            return
        if result.returncode == _ERROR_SERVICE_ALREADY_RUNNING:
            _confirm_idempotent("start", name, result, expected_state="running")
            return
        raise ServiceCommandError(_format_sc_failure("start", name, result))


def _format_sc_failure(verb: str, name: str, result) -> str:
    """Describe a failed sc command with its decoded stdout/stderr."""
    parts = [f"sc {verb} {name} exited with {result.returncode}"]
    stdout = decode_output(result.stdout).strip()
    stderr = decode_output(result.stderr).strip()
    if stdout:
        parts.append(f"stdout: {stdout}")
    if stderr:
        parts.append(f"stderr: {stderr}")
    return "; ".join(parts)


def _confirm_idempotent(verb: str, name: str, result, expected_state: str) -> None:
    """Accept an already-running/already-stopped code only when the real state agrees."""
    state = _query_service_state(name)
    if state == expected_state:
        return
    detail = _format_sc_failure(verb, name, result)
    if state == "unknown":
        raise ServiceCommandError(
            f"{detail}; service state could not be confirmed, so the result is treated as a failure"
        )
    raise ServiceCommandError(f"{detail}; service state is {state}, expected {expected_state}")


def _query_service_state(name: str) -> str:
    """Return "running", "stopped", or "unknown" when sc query cannot confirm either."""
    result = subprocess.run(["sc", "query", name], capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if result.returncode != 0:
        return "unknown"
    stdout = result.stdout or ""
    if "RUNNING" in stdout:
        return "running"
    if "STOPPED" in stdout:
        return "stopped"
    return "unknown"


def _query_running(name: str) -> bool:
    return _query_service_state(name) == "running"


@dataclass(frozen=True)
class ServiceStartTypeAction:
    name: str
    start_type: str
    stop: bool = False
    only_if_disabled: bool = False
    requires_existence = True

    @property
    def action_id(self) -> str:
        return f"service:{self.name}:start_type"

    @property
    def action_type(self) -> str:
        return "service_start_type"

    @property
    def target(self) -> str:
        return self.name

    # ── guard helpers ──

    @staticmethod
    def _is_store_safe_protected(name: str) -> bool:
        return name.strip().casefold() in _STORE_SAFE_PROTECTED_SERVICE_KEYS

    @staticmethod
    def _is_forbidden_action(start_type: str, stop: bool) -> bool:
        """Block any action that would disable or stop a store-safe service."""
        if is_service_disabled(start_type):
            return True
        if stop:
            return True
        return False

    @staticmethod
    def _skip_missing(name: str) -> str:
        """Return the reason for skipping a missing service."""
        if name.casefold() in _OPTIONAL_SERVICE_KEYS:
            return "optional_service_not_present"
        return "service_not_present"

    # ── action protocol ──

    def current(self, backend) -> dict[str, Any]:
        current = backend.get(self.name)
        if current is None:
            return {"exists": False, "start_type": None, "running": False}
        return current

    def desired(self) -> dict[str, Any]:
        return {"exists": True, "start_type": self.start_type, "running": False if self.stop else None}

    def apply(self, backend) -> dict[str, Any]:
        before = self.current(backend)

        # 1. Missing service → skip
        if not before.get("exists"):
            skip_reason = self._skip_missing(self.name)
            return {
                "action_id": self.action_id,
                "action_type": self.action_type,
                "target": self.target,
                "before": before,
                "after": None,
                "verify": {"status": "skipped", "detail": f"{skip_reason}:{self.name}"},
            }

        if self.only_if_disabled and not is_service_disabled(before.get("start_type")):
            return {
                "action_id": self.action_id,
                "action_type": self.action_type,
                "target": self.target,
                "before": before,
                "after": None,
                "verify": {"status": "skipped", "detail": f"service_not_disabled:{self.name}"},
            }

        # 2. Store-safe protection → block
        if self._is_store_safe_protected(self.name) and self._is_forbidden_action(self.start_type, self.stop):
            return {
                "action_id": self.action_id,
                "action_type": self.action_type,
                "target": self.target,
                "before": before,
                "after": None,
                "verify": {"status": "blocked", "detail": f"store_safe_protected:{self.name}"},
            }

        # 3. Proceed normally
        if self.stop:
            backend.stop(self.name)
        backend.set_start_type(self.name, self.start_type)

        after = self.current(backend)
        return {
            "action_id": self.action_id,
            "action_type": self.action_type,
            "target": self.target,
            "before": before,
            "after": after,
        }

    def verify(self, backend) -> dict[str, Any]:
        current = self.current(backend)
        if not current.get("exists"):
            return {"status": "skipped", "current": current, "expected": self.desired(),
                    "detail": "service_not_present"}
        passed = current.get("start_type") == self.start_type
        if self.stop and current.get("running"):
            passed = False
        return {"status": "passed" if passed else "failed", "current": current, "expected": self.desired()}

    def rollback(self, backend, before: dict[str, Any]) -> None:
        if not before.get("exists"):
            return
        backend.set_start_type(self.name, before["start_type"])
        if before.get("running"):
            backend.start(self.name)
        else:
            backend.stop(self.name)
