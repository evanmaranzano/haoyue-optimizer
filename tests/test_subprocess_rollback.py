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
        # rollback_backup resolves actions from the catalog only, so patch
        # the catalog with a rollback-capable action and drive a failing
        # rollback through it: the nonzero exit must surface as exactly one
        # collected aggregation error.
        action = self._action()
        backup = {
            "items": [
                {
                    "optimization_id": "rollback_test",
                    "title": "test",
                    "actions": [
                        {
                            "action_id": action.action_id,
                            "action_type": "subprocess",
                            "target": action.target,
                            "before": {"status": "pending_command"},
                            "verify": {"status": "passed"},
                        }
                    ],
                }
            ]
        }
        backend = FakeSubprocessBackend(returncode=7)
        with patch(
            "haoyue_optimizer.core.executor._catalog_actions",
            return_value={action.action_id: action},
        ):
            result = rollback_backup(backup, subprocess_backend=backend)

        self.assertEqual(backend.commands, [["rollback-cmd"]])
        self.assertEqual(result["attempted"], 1)
        self.assertEqual(len(result["errors"]), 1)
        self.assertEqual(result["errors"][0]["action_id"], action.action_id)
        self.assertIn("7", result["errors"][0]["error"])


if __name__ == "__main__":
    unittest.main()
