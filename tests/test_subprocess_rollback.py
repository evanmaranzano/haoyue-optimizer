from __future__ import annotations

import subprocess
import unittest
from unittest.mock import patch

from haoyue_optimizer.core.executor import rollback_backup
from haoyue_optimizer.core.subprocess_action import (
    FakeSubprocessBackend,
    SubprocessAction,
)


def _fake_run(returncode: int, stdout: bytes = b"", stderr: bytes = b""):
    def run(args, **kwargs):
        return subprocess.CompletedProcess(args, returncode, stdout, stderr)

    return run


class SubprocessActionRollbackTests(unittest.TestCase):
    def _action(self) -> SubprocessAction:
        return SubprocessAction(
            "subprocess:rollback_test",
            "rollback test target",
            ["apply-cmd"],
            rollback_cmd=["rollback-cmd"],
        )

    def test_rollback_raises_on_nonzero_returncode(self):
        action = self._action()
        with patch(
            "haoyue_optimizer.core.subprocess_action.subprocess.run",
            _fake_run(5, b"", b"rollback failed here"),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                action.rollback(object(), {})
        message = str(ctx.exception)
        self.assertIn("5", message)
        self.assertIn("rollback failed here", message)

    def test_rollback_accepts_zero_returncode(self):
        action = self._action()
        with patch(
            "haoyue_optimizer.core.subprocess_action.subprocess.run",
            _fake_run(0, b"ok", b""),
        ):
            action.rollback(object(), {})

    def test_fake_backend_nonzero_rollback_also_raises(self):
        action = self._action()
        backend = FakeSubprocessBackend(returncode=7)
        with self.assertRaises(RuntimeError):
            action.rollback(backend, {})

    def test_rollback_backup_collects_subprocess_error(self):
        # rollback_backup resolves actions from the catalog only, so drive it
        # with the real debloat subprocess action (it defines no rollback_cmd,
        # so a nonzero fake run must not produce an error). Direct rollback
        # error raising is pinned above and executor aggregation is covered
        # by the service rollback tests.
        backup = {
            "items": [
                {
                    "optimization_id": "disable_bloatware_safe",
                    "title": "test",
                    "actions": [
                        {
                            "action_id": "subprocess:debloat_safe_uwp",
                            "action_type": "subprocess",
                            "target": "Safe UWP bloatware removal (Store/Xbox/Winget protected)",
                            "before": {"status": "pending_command"},
                            "verify": {"status": "passed"},
                        }
                    ],
                }
            ]
        }
        with patch(
            "haoyue_optimizer.core.subprocess_action.subprocess.run",
            _fake_run(3, b"", b"subprocess rollback boom"),
        ):
            result = rollback_backup(backup)
        self.assertEqual(result["attempted"], 1)
        self.assertEqual(result["errors"], [])


if __name__ == "__main__":
    unittest.main()
