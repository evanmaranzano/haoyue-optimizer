from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import haoyue_optimizer.main as main_module
import haoyue_optimizer.ui.cli as cli_module


_ROLLBACK_FAILURE = {
    "attempted": 1,
    "errors": [{"action_id": "registry:test", "target": "HKCU\\Test", "error": "boom"}],
}


class CliRollbackExitCodeTests(unittest.TestCase):
    def _run_rollback(self, result):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "backup.json"
            path.write_text("{}", encoding="utf-8")
            with (
                patch.object(main_module, "is_admin", return_value=True),
                patch.object(main_module, "latest_backup", return_value=path),
                patch.object(main_module, "read_backup", return_value={"items": []}),
                patch.object(main_module, "rollback_backup", return_value=result),
            ):
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    code = main_module.main(["rollback"])
        return code, out.getvalue() + err.getvalue()

    def test_rollback_errors_return_nonzero_and_are_reported(self):
        code, text = self._run_rollback(_ROLLBACK_FAILURE)
        self.assertNotEqual(code, 0)
        self.assertIn("boom", text)
        self.assertNotIn("已回滚", text)

    def test_rollback_success_returns_zero(self):
        code, text = self._run_rollback({"attempted": 1, "errors": []})
        self.assertEqual(code, 0)
        self.assertIn("已回滚", text)


class InteractiveRollbackMenuTests(unittest.TestCase):
    def test_menu_does_not_report_success_when_rollback_errors(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "backup.json").write_text("{}", encoding="utf-8")
            with (
                patch.object(cli_module, "clear_screen", lambda: None),
                patch.object(cli_module, "banner", lambda: ""),
                patch.object(cli_module, "backup_root", return_value=root),
                patch.object(cli_module, "read_backup", return_value={"items": []}),
                patch.object(cli_module, "rollback_backup", return_value=_ROLLBACK_FAILURE),
                patch("builtins.input", return_value="1"),
            ):
                out = io.StringIO()
                with redirect_stdout(out):
                    cli_module.rollback_menu()
        text = out.getvalue()
        self.assertIn("boom", text)
        self.assertNotIn("已回滚", text)


if __name__ == "__main__":
    unittest.main()
