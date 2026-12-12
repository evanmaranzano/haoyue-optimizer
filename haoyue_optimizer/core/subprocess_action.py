from __future__ import annotations

import subprocess
from dataclasses import dataclass
from typing import Any

from haoyue_optimizer.core.compat import decode_output


class FakeSubprocessBackend:
    def __init__(self, returncode: int = 0):
        self.commands: list[list[str]] = []
        self.returncode = returncode

    def run(self, cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
        self.commands.append(cmd)
        return subprocess.CompletedProcess(cmd, self.returncode, "", "")


@dataclass(frozen=True)
class SubprocessAction:
    action_id: str
    target: str
    apply_cmd: list[str]
    rollback_cmd: list[str] | None = None
    verify_cmd: list[str] | None = None
    verify_expect_rc: int = 0

    @property
    def action_type(self) -> str:
        return "subprocess"

    def current(self, backend) -> dict[str, Any]:
        if self.verify_cmd and isinstance(backend, FakeSubprocessBackend):
            return {"status": "pending_command"}
        if self.verify_cmd:
            try:
                r = subprocess.run(self.verify_cmd, capture_output=True)
                output = decode_output(r.stdout)
                return {"status": "applied" if r.returncode == self.verify_expect_rc else "not_applied", "output": output[:200]}
            except Exception:
                return {"status": "unknown"}
        return {"status": "pending_command"}

    def desired(self) -> dict[str, Any]:
        return {"status": "will_execute"}

    def apply(self, backend) -> dict[str, Any]:
        before = self.current(backend)
        try:
            if isinstance(backend, FakeSubprocessBackend):
                completed = backend.run(self.apply_cmd)
                rc, out = completed.returncode, ""
            else:
                r = subprocess.run(self.apply_cmd, capture_output=True)
                rc, out = r.returncode, (decode_output(r.stdout) + decode_output(r.stderr))[:200]
            result = {
                "action_id": self.action_id,
                "action_type": self.action_type,
                "target": self.target,
                "before": before,
                "after": {"rc": rc, "output": out},
            }
            if not self.verify_cmd:
                result["verify"] = {"status": "passed" if rc == 0 else "failed", "output": out}
            return result
        except Exception as exc:
            result = {
                "action_id": self.action_id,
                "action_type": self.action_type,
                "target": self.target,
                "before": before,
                "after": {"rc": -1, "output": str(exc)},
            }
            if not self.verify_cmd:
                result["verify"] = {"status": "failed", "output": str(exc)}
            return result

    def verify(self, backend) -> dict[str, Any]:
        if self.verify_cmd:
            try:
                if isinstance(backend, FakeSubprocessBackend):
                    return {"status": "passed"}
                r = subprocess.run(self.verify_cmd, capture_output=True)
                return {"status": "passed" if r.returncode == self.verify_expect_rc else "failed", "output": decode_output(r.stdout)[:200]}
            except Exception as exc:
                return {"status": "failed", "detail": str(exc)}
        # No verify command — trust apply result
        return {"status": "passed"}

    def rollback(self, backend: Any, before: dict[str, Any]) -> None:
        if not self.rollback_cmd:
            return
        if isinstance(backend, FakeSubprocessBackend):
            completed = backend.run(self.rollback_cmd)
            returncode, stdout, stderr = completed.returncode, "", ""
        else:
            result = subprocess.run(self.rollback_cmd, capture_output=True)
            returncode = result.returncode
            stdout = decode_output(result.stdout).strip()
            stderr = decode_output(result.stderr).strip()
        if returncode != 0:
            parts = [
                f"{self.action_id}: rollback command exited with {returncode}: "
                f"{' '.join(str(p) for p in self.rollback_cmd)}"
            ]
            if stdout:
                parts.append(f"stdout: {stdout}")
            if stderr:
                parts.append(f"stderr: {stderr}")
            raise RuntimeError("; ".join(parts))
