from __future__ import annotations

import subprocess
import unittest
from unittest.mock import patch

from haoyue_optimizer.core import service as service_module
from haoyue_optimizer.core.executor import apply_plan, rollback_backup
from haoyue_optimizer.core.power import FakePowerBackend
from haoyue_optimizer.core.registry import FakeRegistryBackend
from haoyue_optimizer.core.scheduled_task import FakeScheduledTaskBackend
from haoyue_optimizer.core.service import (
    FakeServiceBackend,
    ServiceStartTypeAction,
    WindowsServiceBackend,
)
from haoyue_optimizer.core.subprocess_action import FakeSubprocessBackend

_ACTION_ID = "service:DiagTrack:start_type"


class _FakeRegistry:
    def __init__(self, start_value: int = 2):
        self.start_value = start_value

    def read(self, root: str, path: str, name: str) -> dict | None:
        return {"value": self.start_value, "value_type": "dword"}


class _FakeScQuery:
    def __init__(self, *, query_stdout: str, query_rc: int = 0):
        self.query_stdout = query_stdout
        self.query_rc = query_rc

    def __call__(self, args, **kwargs):
        args = list(args)
        if args[:2] == ["sc", "query"]:
            return subprocess.CompletedProcess(args, self.query_rc, self.query_stdout, "")
        raise AssertionError(f"unexpected subprocess.run: {args}")


class WindowsServiceRunningSnapshotTests(unittest.TestCase):
    def _get(self, *, query_stdout: str, query_rc: int = 0) -> dict:
        backend = WindowsServiceBackend()
        with (
            patch("haoyue_optimizer.core.registry.WindowsRegistryBackend", lambda: _FakeRegistry()),
            patch.object(service_module.subprocess, "run", _FakeScQuery(query_stdout=query_stdout, query_rc=query_rc)),
        ):
            return backend.get("DiagTrack")

    def test_unknown_query_is_not_reported_as_stopped(self):
        snapshot = self._get(query_stdout="STATE : 4 RUNNING\n", query_rc=5)
        self.assertIsNone(snapshot["running"])
        self.assertEqual(snapshot["state"], "unknown")

    def test_unparseable_query_is_not_reported_as_stopped(self):
        snapshot = self._get(query_stdout="DISPLAY NAME: RUNNING\n")
        self.assertIsNone(snapshot["running"])
        self.assertEqual(snapshot["state"], "unknown")

    def test_running_query_keeps_bool_true(self):
        snapshot = self._get(query_stdout="STATE : 4 RUNNING\n")
        self.assertIs(snapshot["running"], True)
        self.assertEqual(snapshot["state"], "running")

    def test_stopped_query_keeps_bool_false(self):
        snapshot = self._get(query_stdout="STATE : 1 STOPPED\n")
        self.assertIs(snapshot["running"], False)
        self.assertEqual(snapshot["state"], "stopped")


def _service_backup(*, before: dict) -> dict:
    return {
        "items": [
            {
                "optimization_id": "test_optimization",
                "title": "test",
                "actions": [
                    {
                        "action_id": _ACTION_ID,
                        "action_type": "service_start_type",
                        "target": "DiagTrack",
                        "before": before,
                        "after": {"exists": True, "start_type": "disabled", "running": False},
                        "verify": {"status": "passed"},
                    }
                ],
            }
        ]
    }


class ServiceRollbackStateTests(unittest.TestCase):
    def _rollback(self, backup: dict) -> dict:
        backend = FakeServiceBackend()
        backend.add_service("DiagTrack", "disabled", running=False)
        return rollback_backup(backup, service_backend=backend)

    def test_unknown_before_fails_with_error_and_no_write(self):
        backend = FakeServiceBackend()
        backend.add_service("DiagTrack", "manual", running=False)
        backup = _service_backup(
            before={"exists": True, "start_type": "auto", "running": None, "state": "unknown"}
        )
        result = rollback_backup(backup, service_backend=backend)
        self.assertGreaterEqual(len(result["errors"]), 1)
        self.assertIn("unknown", result["errors"][0]["error"])
        self.assertEqual(backend.get("DiagTrack")["start_type"], "manual")

    def test_legacy_bool_true_rolls_back_and_is_labelled(self):
        backend = FakeServiceBackend()
        backend.add_service("DiagTrack", "disabled", running=False)
        backup = _service_backup(
            before={"exists": True, "start_type": "auto", "running": True}
        )
        result = rollback_backup(backup, service_backend=backend)
        self.assertEqual(result["errors"], [])
        self.assertTrue(result.get("legacy"))
        self.assertTrue(backend.get("DiagTrack")["running"])
        self.assertEqual(backend.get("DiagTrack")["start_type"], "auto")

    def test_legacy_bool_false_rolls_back_and_is_labelled(self):
        backend = FakeServiceBackend()
        backend.add_service("DiagTrack", "disabled", running=True)
        backup = _service_backup(
            before={"exists": True, "start_type": "auto", "running": False}
        )
        result = rollback_backup(backup, service_backend=backend)
        self.assertEqual(result["errors"], [])
        self.assertTrue(result.get("legacy"))
        self.assertFalse(backend.get("DiagTrack")["running"])


class ServiceVerifyUnknownStateTests(unittest.TestCase):
    def test_verify_requires_explicit_stopped_for_stop(self):
        backend = FakeServiceBackend()
        backend.add_service("DiagTrack", "disabled", running=False)
        action = ServiceStartTypeAction("DiagTrack", "disabled", stop=True)
        self.assertEqual(action.verify(backend)["status"], "passed")

    def test_verify_fails_when_running_is_unknown_for_stop(self):
        class _UnknownBackend:
            def get(self, name):
                return {"exists": True, "start_type": "disabled", "running": None, "state": "unknown"}

        action = ServiceStartTypeAction("DiagTrack", "disabled", stop=True)
        self.assertEqual(action.verify(_UnknownBackend())["status"], "failed")


class ServiceApplyUnknownStateTests(unittest.TestCase):
    """An apply must not write when the runtime state cannot be pinned down.

    The plan snapshot was taken while the state was known; the state turns
    unknown between plan and apply (for example ``sc query`` starts failing).
    Writing in that case leaves a backup the rollback must refuse to guess.
    """

    _KNOWN_RUNNING = {"exists": True, "start_type": "auto", "running": True, "state": "running"}
    _KNOWN_STOPPED = {"exists": True, "start_type": "auto", "running": False, "state": "stopped"}
    _UNKNOWN_SNAPSHOTS = (
        {"exists": True, "start_type": "auto", "running": None, "state": "unknown"},
        # Equivalent snapshot without the explicit tri-state field.
        {"exists": True, "start_type": "auto", "running": None},
    )

    def _plan(self, current: dict) -> dict:
        return {
            "preset": "default",
            "items": [
                {
                    "id": "disable_telemetry_and_idle_services",
                    "title": "services",
                    "actions": [
                        {
                            "action_id": _ACTION_ID,
                            "type": "service_start_type",
                            "target": "DiagTrack",
                            "current": current,
                            "desired": {"exists": True, "start_type": "disabled", "running": False},
                        }
                    ],
                }
            ],
        }

    @staticmethod
    def _backends(service_backend) -> dict:
        return {
            "registry_backend": FakeRegistryBackend(),
            "service_backend": service_backend,
            "task_backend": FakeScheduledTaskBackend(),
            "power_backend": FakePowerBackend(active_scheme="scheme-a"),
            "subprocess_backend": FakeSubprocessBackend(),
        }

    def test_apply_blocks_and_rollback_skips_when_runtime_state_turns_unknown(self):
        for unknown in self._UNKNOWN_SNAPSHOTS:
            with self.subTest(snapshot=unknown):
                apply_backend = _RecordingServiceBackend(unknown)
                backup = apply_plan(
                    self._plan(self._KNOWN_RUNNING),
                    write_file=False,
                    **self._backends(apply_backend),
                )
                action_backup = backup["items"][0]["actions"][0]

                self.assertEqual(action_backup["before"], unknown)
                self.assertIsNone(action_backup["after"])
                self.assertEqual(action_backup["verify"]["status"], "blocked")
                self.assertEqual(apply_backend.stop_calls, [])
                self.assertEqual(apply_backend.start_calls, [])
                self.assertEqual(apply_backend.set_calls, [])

                rollback_backend = _RecordingServiceBackend(
                    {"exists": True, "start_type": "disabled", "running": False, "state": "stopped"}
                )
                result = rollback_backup(backup, **self._backends(rollback_backend))
                self.assertEqual(result["attempted"], 0)
                self.assertEqual(result["errors"], [])
                self.assertEqual(rollback_backend.stop_calls, [])
                self.assertEqual(rollback_backend.start_calls, [])
                self.assertEqual(rollback_backend.set_calls, [])

    def test_known_running_state_still_applies_and_rolls_back(self):
        backend = _RecordingServiceBackend(dict(self._KNOWN_RUNNING))
        backup = apply_plan(
            self._plan(dict(self._KNOWN_RUNNING)), write_file=False, **self._backends(backend)
        )
        action_backup = backup["items"][0]["actions"][0]

        self.assertEqual(action_backup["verify"]["status"], "passed")
        self.assertEqual(backend.stop_calls, ["DiagTrack"])
        self.assertEqual(backend.set_calls, [("DiagTrack", "disabled")])
        self.assertEqual(backend.start_calls, [])

        result = rollback_backup(backup, **self._backends(backend))
        self.assertEqual(result["errors"], [])
        self.assertEqual(backend.start_calls, ["DiagTrack"])
        self.assertEqual(backend.snapshot["start_type"], "auto")
        self.assertTrue(backend.snapshot["running"])

    def test_known_stopped_state_still_applies_and_rolls_back(self):
        backend = _RecordingServiceBackend(dict(self._KNOWN_STOPPED))
        backup = apply_plan(
            self._plan(dict(self._KNOWN_STOPPED)), write_file=False, **self._backends(backend)
        )
        action_backup = backup["items"][0]["actions"][0]

        self.assertEqual(action_backup["verify"]["status"], "passed")
        self.assertEqual(backend.stop_calls, ["DiagTrack"])
        self.assertEqual(backend.set_calls, [("DiagTrack", "disabled")])
        self.assertEqual(backend.start_calls, [])

        result = rollback_backup(backup, **self._backends(backend))
        self.assertEqual(result["errors"], [])
        self.assertEqual(backend.stop_calls, ["DiagTrack", "DiagTrack"])
        self.assertEqual(backend.start_calls, [])
        self.assertEqual(backend.snapshot["start_type"], "auto")
        self.assertFalse(backend.snapshot["running"])


class _RecordingServiceBackend:
    """Fixed snapshot backend that records every write call."""

    def __init__(self, snapshot: dict):
        self.snapshot = dict(snapshot)
        self.stop_calls: list[str] = []
        self.start_calls: list[str] = []
        self.set_calls: list[tuple[str, str]] = []

    def get(self, name: str) -> dict:
        return dict(self.snapshot)

    def stop(self, name: str) -> None:
        self.stop_calls.append(name)
        self.snapshot["running"] = False

    def start(self, name: str) -> None:
        self.start_calls.append(name)
        self.snapshot["running"] = True

    def set_start_type(self, name: str, start_type: str) -> None:
        self.set_calls.append((name, start_type))
        self.snapshot["start_type"] = start_type


if __name__ == "__main__":
    unittest.main()
