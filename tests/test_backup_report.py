from __future__ import annotations

import io
import json
import os
import re
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import haoyue_optimizer.core.backup as backup_module
import haoyue_optimizer.ui.cli as cli_module
from haoyue_optimizer.core.backup import latest_backup, write_backup
from haoyue_optimizer.core.report import export_report

_ORDERED_NAME = re.compile(r"^\d{8}-\d{6}-(?P<order>\d+)-[0-9a-f]{8}\.json$")


def _set_mtime(path: Path, seconds: int) -> None:
    timestamp = seconds * 1_000_000_000
    os.utime(path, ns=(timestamp, timestamp))


class BackupReportTests(unittest.TestCase):
    def test_write_backup_uses_unique_names(self):
        backup = {"items": []}
        with TemporaryDirectory() as tmp:
            first = write_backup(backup, backup_dir=Path(tmp))
            second = write_backup(backup, backup_dir=Path(tmp))
            self.assertNotEqual(first.name, second.name)
            self.assertTrue(first.name.endswith(".json"))
            self.assertTrue(second.name.endswith(".json"))

    def test_write_backup_names_carry_increasing_write_order(self):
        with TemporaryDirectory() as tmp:
            first = write_backup({"name": "first", "items": []}, backup_dir=Path(tmp))
            second = write_backup({"name": "second", "items": []}, backup_dir=Path(tmp))
        first_match = _ORDERED_NAME.match(first.name)
        second_match = _ORDERED_NAME.match(second.name)
        self.assertIsNotNone(first_match, first.name)
        self.assertIsNotNone(second_match, second.name)
        self.assertLess(int(first_match.group("order")), int(second_match.group("order")))

    def test_latest_backup_reads_newest_file(self):
        with TemporaryDirectory() as tmp:
            first = write_backup({"name": "first", "items": []}, backup_dir=Path(tmp))
            second = write_backup({"name": "second", "items": []}, backup_dir=Path(tmp))
            # Pin distinct mtimes explicitly instead of sleeping for wall-clock resolution.
            _set_mtime(first, 1_700_000_000)
            _set_mtime(second, 1_700_000_120)
            latest = latest_backup(backup_dir=Path(tmp))
            self.assertEqual(latest, second)
            self.assertNotEqual(first, second)

    def test_latest_backup_prefers_later_write_with_same_mtime(self):
        with TemporaryDirectory() as tmp:
            first = write_backup({"name": "first", "items": []}, backup_dir=Path(tmp))
            second = write_backup({"name": "second", "items": []}, backup_dir=Path(tmp))
            _set_mtime(first, 1_700_000_000)
            _set_mtime(second, 1_700_000_000)
            self.assertEqual(latest_backup(backup_dir=Path(tmp)), second)

    def test_latest_backup_orders_numeric_token_not_lexicographic_name(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            # "9" sorts after "10" lexicographically; numeric order must still win.
            first = root / "20250101-000000-9-ffffffff.json"
            second = root / "20250101-000000-10-00000000.json"
            first.write_text('{"name": "first"}', encoding="utf-8")
            second.write_text('{"name": "second"}', encoding="utf-8")
            _set_mtime(first, 1_700_000_000)
            _set_mtime(second, 1_700_000_000)
            self.assertEqual(latest_backup(backup_dir=root), second)
            self.assertEqual(backup_module.list_backups(root), [first, second])

    def test_latest_backup_prefers_later_write_when_mtime_goes_backwards(self):
        with TemporaryDirectory() as tmp:
            first = write_backup({"name": "first", "items": []}, backup_dir=Path(tmp))
            second = write_backup({"name": "second", "items": []}, backup_dir=Path(tmp))
            _set_mtime(first, 1_700_000_120)
            _set_mtime(second, 1_700_000_000)
            self.assertEqual(latest_backup(backup_dir=Path(tmp)), second)
            self.assertEqual(backup_module.list_backups(Path(tmp)), [first, second])

    def test_latest_backup_prefers_new_write_over_older_legacy_name(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = root / "20250101-000000-deadbeef.json"
            legacy.write_text('{"items": []}', encoding="utf-8")
            _set_mtime(legacy, 1_000_000_000)
            current = write_backup({"name": "current", "items": []}, backup_dir=root)
            self.assertEqual(latest_backup(backup_dir=root), current)

    def test_latest_backup_breaks_legacy_mtime_ties_by_name(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = root / "20250101-000000-aaaaaaaa.json"
            second = root / "20250101-000000-bbbbbbbb.json"
            first.write_text('{"name": "first"}', encoding="utf-8")
            second.write_text('{"name": "second"}', encoding="utf-8")
            _set_mtime(first, 1_700_000_000)
            _set_mtime(second, 1_700_000_000)
            self.assertEqual(latest_backup(backup_dir=root), second)
            self.assertEqual(backup_module.list_backups(root), [first, second])

    def test_latest_backup_returns_none_for_missing_or_empty_directory(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(latest_backup(backup_dir=root / "missing"))
            self.assertIsNone(latest_backup(backup_dir=root))
            self.assertEqual(backup_module.list_backups(root), [])

    def test_report_counts_all_statuses(self):
        backup = {
            "items": [
                {"actions": [
                    {"verify": {"status": "passed"}},
                    {"verify": {"status": "failed"}},
                    {"verify": {"status": "skipped"}},
                    {"verify": {"status": "unsupported"}},
                    {"verify": {"status": "pending_reboot"}},
                    {"verify": {"status": "partial"}},
                    {"verify": {"status": "blocked"}},
                ]}
            ]
        }
        with TemporaryDirectory() as tmp:
            path = export_report({"preset": "safe", "items": []}, backup, report_dir=Path(tmp))
            payload = json.loads(path.read_text(encoding="utf-8"))
        for status in ("passed", "failed", "skipped", "unsupported", "pending_reboot", "partial", "blocked"):
            self.assertEqual(payload["summary"][status], 1)

    def test_unknown_status_counts_as_failed(self):
        backup = {
            "items": [
                {"actions": [
                    {"verify": {"status": "unknown_status"}},
                    {"verify": {"status": "passed"}},
                ]}
            ]
        }
        with TemporaryDirectory() as tmp:
            path = export_report({"preset": "safe", "items": []}, backup, report_dir=Path(tmp))
            payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["summary"]["failed"], 1)
        self.assertEqual(payload["summary"]["passed"], 1)
        self.assertNotIn("unknown_status", payload["summary"])


class RollbackMenuOrderTests(unittest.TestCase):
    def test_rollback_menu_lists_newest_backup_first(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = write_backup({"name": "first", "items": []}, backup_dir=root)
            second = write_backup({"name": "second", "items": []}, backup_dir=root)
            # An older mtime on the later write used to reorder the menu incorrectly.
            _set_mtime(first, 1_700_000_120)
            _set_mtime(second, 1_700_000_000)
            out = io.StringIO()
            with (
                patch.object(cli_module, "clear_screen", lambda: None),
                patch.object(cli_module, "banner", lambda: ""),
                patch.object(cli_module, "backup_root", return_value=root),
                patch.object(cli_module, "read_backup") as read,
                patch.object(cli_module, "rollback_backup", return_value={"errors": []}),
                patch("builtins.input", return_value="1"),
                redirect_stdout(out),
            ):
                cli_module.rollback_menu()
        read.assert_called_once_with(second)
        self.assertIn("已回滚", out.getvalue())


if __name__ == "__main__":
    unittest.main()
