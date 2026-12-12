from __future__ import annotations

import io
import json
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import haoyue_optimizer.main as main_module
import haoyue_optimizer.ui.cli as cli_module
from haoyue_optimizer.core import service as service_module
from haoyue_optimizer.core.executor import rollback_backup

_ACTION_ID = "service:DiagTrack:start_type"
_STATE_CODES = {"STOPPED": 1, "RUNNING": 4, "PAUSED": 7}


class FakeSc:
    """Only answers the sc commands the rollback path issues; anything else is a bug."""

    def __init__(
        self,
        *,
        config_rc=0,
        start_rc=0,
        stop_rc=0,
        query_state="RUNNING",
        query_rc=0,
        display_name=None,
        query_stdout=None,
    ):
        self.config_rc = config_rc
        self.start_rc = start_rc
        self.stop_rc = stop_rc
        self.query_state = query_state
        self.query_rc = query_rc
        self.display_name = display_name
        self.query_stdout = query_stdout
        self.calls: list[list[str]] = []

    def __call__(self, args, **kwargs):
        args = list(args)
        self.calls.append(args)
        if args[:1] != ["sc"] or len(args) < 2:
            raise AssertionError(f"unexpected subprocess.run: {args}")
        verb = args[1]
        if verb == "config":
            return subprocess.CompletedProcess(args, self.config_rc, stdout=b"", stderr=b"")
        if verb == "start":
            return subprocess.CompletedProcess(args, self.start_rc, stdout=b"", stderr=b"Access is denied.")
        if verb == "stop":
            return subprocess.CompletedProcess(args, self.stop_rc, stdout=b"", stderr=b"Access is denied.")
        if verb == "query":
            if self.query_rc != 0:
                return subprocess.CompletedProcess(args, self.query_rc, stdout="", stderr="")
            if self.query_stdout is not None:
                return subprocess.CompletedProcess(args, 0, stdout=self.query_stdout, stderr="")
            lines = ["SERVICE_NAME: DiagTrack"]
            if self.display_name is not None:
                lines.append(f"DISPLAY NAME: {self.display_name}")
            lines.append(f"STATE : {_STATE_CODES[self.query_state]} {self.query_state}")
            return subprocess.CompletedProcess(args, 0, stdout="\n".join(lines) + "\n", stderr="")
        raise AssertionError(f"unexpected sc verb: {verb}")


def _service_backup(*, running: bool, start_type: str = "auto") -> dict:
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
                        "before": {"exists": True, "start_type": start_type, "running": running},
                        "after": {"exists": True, "start_type": "disabled", "running": False},
                        "verify": {"status": "passed"},
                    }
                ],
            }
        ]
    }


class ServiceRollbackBackendTests(unittest.TestCase):
    def _rollback(self, fake: FakeSc, backup: dict) -> dict:
        with patch.object(service_module.subprocess, "run", fake):
            return rollback_backup(backup)

    def test_start_failure_is_collected_as_error(self):
        result = self._rollback(FakeSc(start_rc=5), _service_backup(running=True))
        self.assertEqual(result["attempted"], 1)
        self.assertGreaterEqual(len(result["errors"]), 1)
        error = result["errors"][0]["error"]
        self.assertIn("sc start DiagTrack", error)
        self.assertIn("5", error)
        self.assertIn("Access is denied.", error)

    def test_stop_failure_is_collected_as_error(self):
        result = self._rollback(FakeSc(stop_rc=5), _service_backup(running=False))
        self.assertEqual(result["attempted"], 1)
        self.assertGreaterEqual(len(result["errors"]), 1)
        self.assertIn("sc stop DiagTrack", result["errors"][0]["error"])

    def test_start_already_running_is_idempotent_success(self):
        result = self._rollback(
            FakeSc(start_rc=1056, query_state="RUNNING"), _service_backup(running=True)
        )
        self.assertEqual(result["attempted"], 1)
        self.assertEqual(result["errors"], [])

    def test_stop_not_active_is_idempotent_success(self):
        result = self._rollback(
            FakeSc(stop_rc=1062, query_state="STOPPED"), _service_backup(running=False)
        )
        self.assertEqual(result["attempted"], 1)
        self.assertEqual(result["errors"], [])

    def test_fake_sc_emits_real_state_code_for_stopped(self):
        completed = FakeSc(query_state="STOPPED")(["sc", "query", "DiagTrack"])
        self.assertIn("STATE : 1 STOPPED", completed.stdout)
        self.assertNotIn("STATE : 4 STOPPED", completed.stdout)

    @unittest.skip('red-first: needs the strict STATE-line parser')
    def test_start_confirmation_ignores_display_name_running(self):
        result = self._rollback(
            FakeSc(start_rc=1056, display_name="RUNNING", query_state="STOPPED"),
            _service_backup(running=True),
        )
        self.assertGreaterEqual(len(result["errors"]), 1)
        self.assertIn("state is stopped", result["errors"][0]["error"])
        self.assertIn("expected running", result["errors"][0]["error"])

    @unittest.skip('red-first: needs the strict STATE-line parser')
    def test_stop_confirmation_ignores_display_name_stopped(self):
        result = self._rollback(
            FakeSc(stop_rc=1062, display_name="STOPPED", query_state="PAUSED"),
            _service_backup(running=False),
        )
        self.assertGreaterEqual(len(result["errors"]), 1)
        self.assertIn("state is unknown", result["errors"][0]["error"])
        self.assertIn("expected stopped", result["errors"][0]["error"])

    @unittest.skip('red-first: needs the strict STATE-line parser')
    def test_conflicting_state_lines_are_not_trusted(self):
        result = self._rollback(
            FakeSc(
                start_rc=1056,
                query_stdout="SERVICE_NAME: DiagTrack\nSTATE : 1 STOPPED\nSTATE : 4 RUNNING\n",
            ),
            _service_backup(running=True),
        )
        self.assertGreaterEqual(len(result["errors"]), 1)
        self.assertIn("state is unknown", result["errors"][0]["error"])

    def test_start_already_running_but_stopped_is_error(self):
        result = self._rollback(
            FakeSc(start_rc=1056, query_state="STOPPED"), _service_backup(running=True)
        )
        self.assertGreaterEqual(len(result["errors"]), 1)
        self.assertIn("sc start DiagTrack", result["errors"][0]["error"])

    def test_stop_not_active_but_running_is_error(self):
        result = self._rollback(
            FakeSc(stop_rc=1062, query_state="RUNNING"), _service_backup(running=False)
        )
        self.assertGreaterEqual(len(result["errors"]), 1)
        self.assertIn("sc stop DiagTrack", result["errors"][0]["error"])

    def test_start_already_running_with_failed_query_is_error(self):
        result = self._rollback(
            FakeSc(start_rc=1056, query_rc=5), _service_backup(running=True)
        )
        self.assertGreaterEqual(len(result["errors"]), 1)
        self.assertIn("could not be confirmed", result["errors"][0]["error"])


class CliServiceRollbackTests(unittest.TestCase):
    def _run_main_rollback(self, fake: FakeSc, backup: dict) -> tuple[int, str]:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "backup.json"
            path.write_text(json.dumps(backup), encoding="utf-8")
            with (
                patch.object(main_module, "is_admin", return_value=True),
                patch.object(main_module, "latest_backup", return_value=path),
                patch.object(service_module.subprocess, "run", fake),
            ):
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    code = main_module.main(["rollback"])
        return code, out.getvalue() + err.getvalue()

    def test_cli_returns_six_when_start_fails(self):
        code, text = self._run_main_rollback(FakeSc(start_rc=5), _service_backup(running=True))
        self.assertEqual(code, 6)
        self.assertNotIn("已回滚", text)
        self.assertIn("DiagTrack", text)

    def test_cli_returns_six_when_stop_fails(self):
        code, text = self._run_main_rollback(FakeSc(stop_rc=5), _service_backup(running=False))
        self.assertEqual(code, 6)
        self.assertNotIn("已回滚", text)
        self.assertIn("DiagTrack", text)

    def test_cli_reports_success_when_start_already_running(self):
        code, text = self._run_main_rollback(
            FakeSc(start_rc=1056, query_state="RUNNING"), _service_backup(running=True)
        )
        self.assertEqual(code, 0)
        self.assertIn("已回滚", text)


class InteractiveServiceRollbackTests(unittest.TestCase):
    def test_menu_does_not_report_success_when_start_fails(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "20260101-000000-abcd1234.json").write_text(
                json.dumps(_service_backup(running=True)), encoding="utf-8"
            )
            with (
                patch.object(cli_module, "clear_screen", lambda: None),
                patch.object(cli_module, "banner", lambda: ""),
                patch.object(cli_module, "backup_root", return_value=root),
                patch.object(service_module.subprocess, "run", FakeSc(start_rc=5)),
                patch("builtins.input", return_value="1"),
            ):
                out = io.StringIO()
                with redirect_stdout(out):
                    cli_module.rollback_menu()
        text = out.getvalue()
        self.assertNotIn("已回滚", text)
        self.assertIn("错误", text)
        self.assertIn("DiagTrack", text)


if __name__ == "__main__":
    unittest.main()
