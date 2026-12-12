from __future__ import annotations

import unittest

from haoyue_optimizer.core.registry import RegistrySetAction
from haoyue_optimizer.core.subprocess_action import SubprocessAction
from haoyue_optimizer.optimizations.catalog import get_optimizations
from haoyue_optimizer.optimizations.denylist import DANGEROUS_PATTERNS, find_violations

EXPECTED_TOKENS = (
    "overlaytestmode",
    "useplatformtick",
    "fsutil 8dot3name set 0",
    "mousedataqueuesize",
    "autorestartshell",
    "timeoutvalue",
    "lsass.exe",
)


class DenylistCoverageTests(unittest.TestCase):
    def test_all_seven_removed_tweaks_are_covered(self):
        joined = " | ".join(pattern.token.lower() for pattern in DANGEROUS_PATTERNS)
        for token in EXPECTED_TOKENS:
            self.assertIn(token, joined)

    def test_current_catalog_has_no_violations(self):
        actions = [action for optimization in get_optimizations() for action in optimization.actions]
        self.assertEqual(find_violations(actions), [])

    def test_historical_bad_actions_are_all_caught(self):
        bad = [
            RegistrySetAction("HKLM", r"SOFTWARE\Microsoft\Windows\Dwm", "OverlayTestMode", 0, "dword"),
            SubprocessAction(
                "subprocess:bcdedit_useplatformtick",
                "bcdedit useplatformtick yes",
                ["bcdedit", "/set", "useplatformtick", "yes"],
            ),
            SubprocessAction(
                "subprocess:fsutil_8dot3",
                "fsutil 8dot3name set 0",
                ["fsutil", "8dot3name", "set", "0"],
            ),
            RegistrySetAction(
                "HKLM", r"SYSTEM\CurrentControlSet\Services\mouclass\Parameters", "MouseDataQueueSize", 16, "dword"
            ),
            RegistrySetAction(
                "HKCU", r"SOFTWARE\Microsoft\Windows\NT\CurrentVersion\Winlogon", "AutoRestartShell", 0, "dword"
            ),
            RegistrySetAction("HKLM", r"SYSTEM\CurrentControlSet\Services\Disk", "TimeOutValue", 0, "dword"),
            RegistrySetAction(
                "HKLM",
                r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\lsass.exe\PerfOptions",
                "CpuPriorityClass",
                1,
                "dword",
            ),
        ]
        found = {token for _, token in find_violations(bad)}
        self.assertEqual(found, set(EXPECTED_TOKENS))


OLD_DENYLIST = ("lsass.exe", "mousedataqueuesize", "autorestartshell", "timeoutvalue")


class DenylistOldCheckGapTests(unittest.TestCase):
    def test_old_four_token_check_misses_three_removed_tweaks(self):
        removed = [
            RegistrySetAction("HKLM", r"SOFTWARE\Microsoft\Windows\Dwm", "OverlayTestMode", 0, "dword"),
            SubprocessAction(
                "subprocess:bcdedit_useplatformtick",
                "bcdedit useplatformtick yes",
                ["bcdedit", "/set", "useplatformtick", "yes"],
            ),
            SubprocessAction(
                "subprocess:fsutil_8dot3",
                "fsutil 8dot3name set 0",
                ["fsutil", "8dot3name", "set", "0"],
            ),
        ]

        def old_check(actions):
            return [
                action
                for action in actions
                if any(token in str(getattr(action, "target", "")).lower() for token in OLD_DENYLIST)
            ]

        self.assertEqual(old_check(removed), [])
        self.assertEqual(len(find_violations(removed)), 3)


if __name__ == "__main__":
    unittest.main()
