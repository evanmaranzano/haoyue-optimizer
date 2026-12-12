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

    def test_version_literal_survives_hash_inside_earlier_string(self):
        # A "#" inside an earlier double-quoted string must not turn the rest
        # of the line into a comment and swallow the real version literal.
        synthetic = f'$tag = "plain # sign"; $Script:ToolVersion = "{VERSION}"\n'
        self.assertEqual(_hardcoded_version_literals(synthetic), [VERSION])

    def test_version_literal_survives_block_comment_marker_inside_earlier_string(self):
        # A "<#" inside an earlier double-quoted string must not start a
        # block comment that swallows the real version literal on that line.
        synthetic = f'$tag = "block <# marker"; $Script:ToolVersion = "{VERSION}"\n'
        self.assertEqual(_hardcoded_version_literals(synthetic), [VERSION])

    def test_version_literal_survives_hash_inside_earlier_single_quoted_string(self):
        # A "#" inside an earlier single-quoted string must not turn the rest
        # of the line into a comment and swallow the real version literal.
        synthetic = f"$tag = 'plain # sign'; $Script:ToolVersion = \"{VERSION}\"\n"
        self.assertEqual(_hardcoded_version_literals(synthetic), [VERSION])

    def test_version_literal_survives_block_comment_marker_inside_single_quoted_string(self):
        # A "<#" inside an earlier single-quoted string must not start a
        # block comment that swallows the real version literal on that line.
        synthetic = f"$tag = 'block <# marker'; $Script:ToolVersion = \"{VERSION}\"\n"
        self.assertEqual(_hardcoded_version_literals(synthetic), [VERSION])


def _hardcoded_version_literals(text: str) -> list[str]:
    """Return quoted VERSION literals in code, skipping comments.

    Scans the text tracking whether it is inside a double-quoted string,
    a single-quoted string, a ``#`` line comment, or a ``<# ... #>`` block
    comment, so marker sequences that appear inside a string (``"plain #
    sign"``, ``'plain # sign'``) never start a comment. Backtick escapes
    (`` `" ``) keep the scanner inside a double-quoted string; in a
    single-quoted string a backtick is literal and only ``''`` escapes a
    quote. Only complete double-quoted string occurrences are collected:
    ``$Script:ToolVersion = "4.0.1"`` yields one literal, ``"v4.0.1"``
    yields none.
    """
    literals: list[str] = []
    buffer: list[str] = []
    in_string = False
    in_single_string = False
    i = 0
    while i < len(text):
        ch = text[i]
        nxt = text[i + 1 : i + 2]
        if in_string:
            if ch == "`" and i + 1 < len(text):
                # Verbatim string character (PS1 escape): never taken as
                # the closing quote or a comment marker.
                buffer.append(ch)
                buffer.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                if nxt == '"':
                    # A doubled quote inside a string ("") is a verbatim
                    # quote in PS1 strings, not the closing quote.
                    buffer.append('"')
                    i += 2
                    continue
                if "".join(buffer) == VERSION:
                    literals.append(VERSION)
                buffer = []
                in_string = False
                i += 1
                continue
            buffer.append(ch)
            i += 1
            continue
        if in_single_string:
            if ch == "'":
                if nxt == "'":
                    # A doubled quote inside a single-quoted string ('')
                    # is a verbatim quote, not the closing quote.
                    i += 2
                    continue
                in_single_string = False
                i += 1
                continue
            # A backtick is literal in a single-quoted string, so there is
            # no escape to honour and no comment can start here.
            i += 1
            continue
        if ch == '"':
            buffer = []
            in_string = True
            i += 1
            continue
        if ch == "'":
            in_single_string = True
            i += 1
            continue
        if ch == "<" and nxt == "#":
            end = text.find("#>", i + 2)
            if end == -1:
                break
            i = end + 2
            continue
        if ch == "#":
            end = text.find("\n", i)
            if end == -1:
                break
            i = end + 1
            continue
        i += 1
    return literals


if __name__ == "__main__":
    unittest.main()
