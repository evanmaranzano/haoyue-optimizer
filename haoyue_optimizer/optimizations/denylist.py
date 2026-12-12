"""Known-dangerous tweaks removed from the catalog.

The denylist is a regression guard: if any of these patterns reappears in the
catalog, ``tests/test_denylist.py`` fails. It cannot judge new tweaks, so new
catalog entries still need manual review.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable


@dataclass(frozen=True)
class DeniedPattern:
    token: str
    reason: str


DANGEROUS_PATTERNS: tuple[DeniedPattern, ...] = (
    DeniedPattern("overlaytestmode", "DWM overlay test mode is a compatibility hack, not an optimization"),
    DeniedPattern("useplatformtick", "bcdedit useplatformtick changes the system clock source"),
    DeniedPattern("fsutil 8dot3name set 0", "fsutil 8dot3name set 0 re-enables 8.3 name creation globally"),
    DeniedPattern("mousedataqueuesize", "shrinking MouseDataQueueSize breaks high-polling-rate mice"),
    DeniedPattern("autorestartshell", "AutoRestartShell=0 disables automatic Explorer recovery"),
    DeniedPattern("timeoutvalue", "Disk TimeOutValue=0 removes the storage timeout"),
    DeniedPattern("lsass.exe", "lsass IFEO priority tweaks are unsafe and unsupported"),
)


def _haystack(action: Any) -> str:
    parts = [
        str(getattr(action, "action_id", "")),
        str(getattr(action, "target", "")),
        str(getattr(action, "path", "")),
        str(getattr(action, "name", "")),
    ]
    for attribute in ("apply_cmd", "rollback_cmd", "verify_cmd"):
        command = getattr(action, attribute, None)
        if command:
            parts.extend(str(part) for part in command)
    return " ".join(parts).lower()


def find_violations(actions: Iterable[Any]) -> list[tuple[str, str]]:
    """Return ``(action_id, denied_token)`` pairs found in the given actions."""
    violations: list[tuple[str, str]] = []
    for action in actions:
        haystack = _haystack(action)
        for pattern in DANGEROUS_PATTERNS:
            if pattern.token in haystack:
                violations.append((str(getattr(action, "action_id", "unknown")), pattern.token))
    return violations
