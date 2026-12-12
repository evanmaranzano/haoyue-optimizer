from __future__ import annotations

import subprocess
import unittest
from unittest.mock import patch

from haoyue_optimizer.core import service as service_module
from haoyue_optimizer.core.service import ServiceCommandError, WindowsServiceBackend


def _completed(args, returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(args, returncode, stdout, stderr)


class ServiceStateQueryTests(unittest.TestCase):
    def _query(self, stdout: str, returncode: int = 0) -> str:
        with patch.object(
            service_module.subprocess,
            "run",
            return_value=_completed(["sc", "query", "DiagTrack"], returncode, stdout),
        ):
            return service_module._query_service_state("DiagTrack")

    def test_state_line_running_is_running(self):
        self.assertEqual(self._query("SERVICE_NAME: DiagTrack\nSTATE : 4 RUNNING\n"), "running")

    def test_state_line_stopped_is_stopped(self):
        self.assertEqual(self._query("SERVICE_NAME: DiagTrack\nSTATE : 1 STOPPED\n"), "stopped")

    def test_display_name_running_does_not_override_stopped_state(self):
        self.assertEqual(
            self._query("SERVICE_NAME: DiagTrack\nDISPLAY NAME: RUNNING\nSTATE : 1 STOPPED\n"),
            "stopped",
        )

    def test_display_name_stopped_does_not_override_running_state(self):
        self.assertEqual(
            self._query("SERVICE_NAME: DiagTrack\nDISPLAY NAME: STOPPED\nSTATE : 4 RUNNING\n"),
            "running",
        )

    def test_code_and_label_conflict_is_unknown(self):
        self.assertEqual(self._query("STATE : 4 STOPPED\n"), "unknown")

    def test_code_and_paused_label_conflict_is_unknown(self):
        self.assertEqual(
            self._query("SERVICE_NAME: DiagTrack\nDISPLAY NAME: STOPPED\nSTATE : 4 PAUSED\n"),
            "unknown",
        )

    def test_missing_state_line_is_unknown(self):
        self.assertEqual(
            self._query("SERVICE_NAME: DiagTrack\nDISPLAY NAME: RUNNING\n"), "unknown"
        )

    def test_conflicting_state_lines_are_unknown(self):
        self.assertEqual(self._query("STATE : 1 STOPPED\nSTATE : 4 RUNNING\n"), "unknown")

    def test_query_failure_is_unknown(self):
        self.assertEqual(self._query("STATE : 4 RUNNING\n", returncode=5), "unknown")


def _fake_sc(*, action_verb: str, action_rc: int, query_stdout: str, query_rc: int = 0):
    def run(args, **kwargs):
        args = list(args)
        verb = args[1]
        if verb == action_verb:
            return _completed(args, action_rc, b"", b"Access is denied.")
        if verb == "query":
            return _completed(args, query_rc, query_stdout, "")
        raise AssertionError(f"unexpected sc verb: {verb}")

    return run


class ServiceIdempotentConfirmationTests(unittest.TestCase):
    def test_start_accepts_running_state(self):
        backend = WindowsServiceBackend()
        with patch.object(
            service_module.subprocess,
            "run",
            _fake_sc(action_verb="start", action_rc=1056, query_stdout="STATE : 4 RUNNING\n"),
        ):
            backend.start("DiagTrack")

    def test_start_rejects_stopped_state_even_if_display_name_says_running(self):
        backend = WindowsServiceBackend()
        with patch.object(
            service_module.subprocess,
            "run",
            _fake_sc(
                action_verb="start",
                action_rc=1056,
                query_stdout="DISPLAY NAME: RUNNING\nSTATE : 1 STOPPED\n",
            ),
        ):
            with self.assertRaises(ServiceCommandError):
                backend.start("DiagTrack")

    def test_stop_accepts_stopped_state(self):
        backend = WindowsServiceBackend()
        with patch.object(
            service_module.subprocess,
            "run",
            _fake_sc(action_verb="stop", action_rc=1062, query_stdout="STATE : 1 STOPPED\n"),
        ):
            backend.stop("DiagTrack")

    def test_stop_rejects_unconfirmed_state_even_if_display_name_says_stopped(self):
        backend = WindowsServiceBackend()
        with patch.object(
            service_module.subprocess,
            "run",
            _fake_sc(
                action_verb="stop",
                action_rc=1062,
                query_stdout="DISPLAY NAME: STOPPED\nSTATE : 4 PAUSED\n",
            ),
        ):
            with self.assertRaises(ServiceCommandError):
                backend.stop("DiagTrack")


class ServiceStateParserTests(unittest.TestCase):
    def test_missing_state_line_raises(self):
        with self.assertRaises(service_module.ServiceStateParseError):
            service_module._parse_service_state("DISPLAY NAME: RUNNING\n")

    def test_code_label_conflict_raises(self):
        with self.assertRaises(service_module.ServiceStateParseError):
            service_module._parse_service_state("STATE : 4 STOPPED\n")

    def test_conflicting_state_lines_raise(self):
        with self.assertRaises(service_module.ServiceStateParseError):
            service_module._parse_service_state("STATE : 1 STOPPED\nSTATE : 4 RUNNING\n")

    def test_state_other_than_running_or_stopped_raises(self):
        with self.assertRaises(service_module.ServiceStateParseError):
            service_module._parse_service_state("STATE : 7 PAUSED\n")


if __name__ == "__main__":
    unittest.main()
