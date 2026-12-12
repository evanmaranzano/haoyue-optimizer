from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import haoyue_optimizer.core.backup as backup_module


class AtomicBackupTests(unittest.TestCase):
    def test_replace_failure_leaves_no_partial_backup(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch("os.replace", side_effect=OSError("replace failed")):
                with self.assertRaises(OSError):
                    backup_module.write_backup({"items": []}, backup_dir=root)
            self.assertEqual(list(root.glob("*.json")), [])
            self.assertEqual(list(root.glob("*.tmp*")), [])

    def test_fsync_failure_leaves_no_partial_backup(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch("os.fsync", side_effect=OSError("fsync failed")):
                with self.assertRaises(OSError):
                    backup_module.write_backup({"items": []}, backup_dir=root)
            self.assertEqual(list(root.glob("*.json")), [])
            self.assertEqual(list(root.glob("*.tmp*")), [])

    def test_success_publishes_with_atomic_replace(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            real_replace = os.replace
            calls = []

            def spy(src, dst):
                calls.append((Path(src), Path(dst)))
                return real_replace(src, dst)

            with patch("os.replace", side_effect=spy):
                path = backup_module.write_backup({"items": []}, backup_dir=root)

            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][1], path)
            self.assertFalse(calls[0][0].exists())
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["items"], [])

    def test_latest_backup_ignores_temporary_files(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "backup.json.tmp-abc").write_text("{", encoding="utf-8")
            self.assertIsNone(backup_module.latest_backup(root))

    def test_failed_write_preserves_existing_backup(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            existing = root / "existing.json"
            existing.write_text('{"items": [{"id": "old"}]}', encoding="utf-8")
            with patch("os.replace", side_effect=OSError("replace failed")):
                with self.assertRaises(OSError):
                    backup_module.write_backup({"items": []}, backup_dir=root)
            self.assertEqual(json.loads(existing.read_text(encoding="utf-8"))["items"], [{"id": "old"}])
            self.assertEqual(list(root.glob("*.tmp*")), [])
            self.assertEqual(backup_module.latest_backup(root), existing)


if __name__ == "__main__":
    unittest.main()
