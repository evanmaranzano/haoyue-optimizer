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
        self.assertEqual(_hardcoded_version_literals(self.text), [VERSION])

    def test_comment_version_is_not_counted_as_a_literal(self):
        # The old count-based check fails this synthetic PS1 because the
        # version also appears in a line comment and a block comment.
        synthetic = (
            f'# ToolVersion {VERSION} (see release notes)\n'
            f'<# Block comment mentioning {VERSION} #>\n'
            f'$Script:ToolVersion = "{VERSION}"\n'
        )
        self.assertNotEqual(synthetic.count(VERSION), 1)
        self.assertEqual(_hardcoded_version_literals(synthetic), [VERSION])

    def test_repeated_real_literal_still_detected(self):
        synthetic = (
            f'$Script:ToolVersion = "{VERSION}"\n'
            f'$other = "{VERSION}"\n'
        )
        self.assertEqual(_hardcoded_version_literals(synthetic), [VERSION, VERSION])


def _hardcoded_version_literals(text: str) -> list[str]:
    """Return quoted VERSION literals in code, ignoring <#> blocks and # comments."""
    without_blocks = re.sub(r"<#.*?#>", "", text, flags=re.DOTALL)
    stripped_lines = []
    for line in without_blocks.splitlines():
        stripped_lines.append(line.split("#", 1)[0])
    code = "\n".join(stripped_lines)
    return [VERSION] * len(re.findall(rf'"{re.escape(VERSION)}"', code))


if __name__ == "__main__":
    unittest.main()
