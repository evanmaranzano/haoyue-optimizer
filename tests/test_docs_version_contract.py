from __future__ import annotations

import re
import unittest
from pathlib import Path

from haoyue_optimizer import VERSION

ROOT = Path(__file__).resolve().parent.parent


class ClaudeMdContractTests(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")

    def test_no_stale_preset_names(self):
        self.assertNotIn("`safe`", self.text)
        self.assertNotIn("`aggressive`", self.text)
        self.assertNotIn("两档预设", self.text)

    def test_no_stale_absolute_paths_or_pythonpath(self):
        for token in ("F:/", "$env:PYTHONPATH", "C:/Users/Administrator"):
            self.assertNotIn(token, self.text)

    def test_uses_current_spec_and_relative_test_command(self):
        self.assertIn("皓月定制优化工具-v4.spec", self.text)
        self.assertNotIn("v3.spec", self.text)
        self.assertIn("python -m unittest discover -s tests -t .", self.text)


class PowerShellVersionContractTests(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "scripts" / "Win11-Optimize-Pro.ps1").read_text(encoding="utf-8-sig")

    def test_version_is_declared_once_from_a_single_source(self):
        matches = re.findall(r'\$Script:ToolVersion\s*=\s*"([^"]+)"', self.text)
        self.assertEqual(matches, [VERSION])

    def test_no_other_hardcoded_version_literal(self):
        self.assertEqual(self.text.count(VERSION), 1)


if __name__ == "__main__":
    unittest.main()
