from __future__ import annotations

import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "haoyue_optimizer"


class StaticEncodingRulesTests(unittest.TestCase):
    def _python_files(self):
        return sorted(PACKAGE.rglob("*.py"))

    def test_no_hardcoded_gbk_decoding(self):
        # The legacy check bans encoding="gbk" outright. The one sanctioned
        # form is compat.decode_output(data, encoding="gbk") with an explicit
        # parameter, so strip that exact call shape before scanning.
        offenders = []
        for path in self._python_files():
            text = path.read_text(encoding="utf-8")
            text = text.replace('decode_output(result.stdout, encoding="gbk")', "")
            text = text.replace("decode_output(result.stdout, encoding='gbk')", "")
            if 'encoding="gbk"' in text or "encoding='gbk'" in text:
                offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, [], "hardcoded gbk decoding outside the compat helper")

    def test_no_hardcoded_gbk_decode_call(self):
        # bytes.decode('gbk') is the same hardcoded-decoding smell in call form;
        # compat.decode_output(..., encoding="gbk") stays legal because it is
        # not a .decode("gbk") call and its encoding is explicit.
        offenders = []
        for path in self._python_files():
            text = path.read_text(encoding="utf-8")
            if '.decode("gbk"' in text or ".decode('gbk'" in text:
                offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, [], "hardcoded .decode('gbk') outside the compat helper")

    def test_no_hardcoded_powershell_interpreter_outside_compat(self):
        offenders = []
        for path in self._python_files():
            if path.name == "compat.py":
                continue
            text = path.read_text(encoding="utf-8")
            if '"powershell"' in text or "'powershell'" in text:
                offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, [], "hardcoded powershell interpreter; use compat.powershell_exe()")


class CompatCodecTests(unittest.TestCase):
    def test_decode_output_accepts_utf8_and_gbk_bytes(self):
        from haoyue_optimizer.core import compat

        self.assertEqual(compat.decode_output("中文".encode("utf-8")), "中文")
        self.assertEqual(compat.decode_output("中文".encode("gbk")), "中文")

    def test_decode_output_never_raises_on_bad_bytes(self):
        from haoyue_optimizer.core import compat

        self.assertIsInstance(compat.decode_output(b"\xff\xfe\xfa"), str)

    def test_powershell_exe_is_available(self):
        from haoyue_optimizer.core import compat

        self.assertTrue(compat.powershell_exe())


class ExplicitEncodingTests(unittest.TestCase):
    def test_decode_output_explicit_gbk_decodes_chinese(self):
        from haoyue_optimizer.core import compat

        self.assertEqual(compat.decode_output("中文".encode("gbk"), encoding="gbk"), "中文")

    def test_decode_output_heuristic_still_handles_gbk_chinese(self):
        from haoyue_optimizer.core import compat

        self.assertEqual(compat.decode_output("中文".encode("gbk")), "中文")

    def test_decode_output_heuristic_handles_cp1252_sample(self):
        from haoyue_optimizer.core import compat

        self.assertEqual(compat.decode_output(b"Caf\xe9"), "Café")

    def test_decode_output_explicit_encoding_never_raises_on_bad_bytes(self):
        from haoyue_optimizer.core import compat

        self.assertIsInstance(compat.decode_output(b"\xff\xfe\xfa", encoding="gbk"), str)
        self.assertIsInstance(compat.decode_output(b"\xff\xfe\xfa"), str)

    def test_decode_output_explicit_roundtrip_of_latin1_fallback(self):
        # b"\xff" is not valid GBK, so the explicit gbk decode must fail and
        # fall back to latin-1: ÿ (U+00FF), not the U+FFFD replacement that
        # errors="replace" would silently produce.
        from haoyue_optimizer.core import compat

        self.assertEqual(compat.decode_output(b"\xff", encoding="gbk"), "ÿ")


class SubprocessActionCaptureTests(unittest.TestCase):
    def test_verify_captures_bytes_without_encoding_kwarg(self):
        from haoyue_optimizer.core.subprocess_action import SubprocessAction

        action = SubprocessAction("subprocess:test", "target", ["cmd"], verify_cmd=["cmd"])
        completed = subprocess.CompletedProcess(["cmd"], 0, b"ok", b"")
        with patch("haoyue_optimizer.core.subprocess_action.subprocess.run", return_value=completed) as run:
            result = action.verify(object())
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["output"], "ok")
        kwargs = run.call_args.kwargs
        self.assertNotIn("encoding", kwargs)
        self.assertNotIn("text", kwargs)

    def test_apply_captures_bytes_without_encoding_kwarg(self):
        from haoyue_optimizer.core.subprocess_action import SubprocessAction

        action = SubprocessAction("subprocess:test", "target", ["cmd"])
        completed = subprocess.CompletedProcess(["cmd"], 0, b"ok", b"")
        with patch("haoyue_optimizer.core.subprocess_action.subprocess.run", return_value=completed) as run:
            result = action.apply(object())
        self.assertEqual(result["after"]["rc"], 0)
        self.assertEqual(result["after"]["output"], "ok")
        kwargs = run.call_args.kwargs
        self.assertNotIn("encoding", kwargs)
        self.assertNotIn("text", kwargs)


if __name__ == "__main__":
    unittest.main()
