from __future__ import annotations

import unittest

from haoyue_optimizer.core.registry import RegistrySetAction
from haoyue_optimizer.optimizations import gaming
from haoyue_optimizer.optimizations.catalog import get_optimizations

CANONICAL = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile"
LEGACY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Multimedia\SystemProfile"


def _mmcss_actions():
    return [
        action
        for item in get_optimizations()
        for action in item.actions
        if action.action_type == "registry_set" and r"Multimedia\SystemProfile" in action.target
    ]


class MmcssConstantTests(unittest.TestCase):
    def test_constant_is_the_windows_nt_path(self):
        self.assertEqual(gaming.MMCSS_SYSTEM_PROFILE, CANONICAL)

    def test_every_catalog_mmcss_action_uses_the_constant(self):
        actions = _mmcss_actions()
        self.assertTrue(actions)
        for action in actions:
            self.assertTrue(
                action.path == gaming.MMCSS_SYSTEM_PROFILE
                or action.path.startswith(gaming.MMCSS_SYSTEM_PROFILE + "\\"),
                action.target,
            )

    def test_validator_rejects_legacy_path_without_windows_nt(self):
        bad = RegistrySetAction("HKLM", LEGACY, "SystemResponsiveness", 10, "dword")
        self.assertTrue(gaming.mmcss_path_violations([bad]))

    def test_validator_accepts_canonical_path(self):
        good = RegistrySetAction("HKLM", CANONICAL, "SystemResponsiveness", 10, "dword")
        self.assertEqual(gaming.mmcss_path_violations([good]), [])


if __name__ == "__main__":
    unittest.main()
