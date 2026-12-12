from __future__ import annotations

import inspect
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent

from haoyue_optimizer import DEFAULT_PRESET, PRESETS
from haoyue_optimizer.core.advisory import AdvisoryAction
from haoyue_optimizer.core.cleanup import FileCleanupAction
import haoyue_optimizer.core.compat as compat_module
from haoyue_optimizer.core.compat import STORE_SAFE_DEFAULT_START_TYPES, STORE_SAFE_PROTECTED_SERVICES
from haoyue_optimizer.core.executor import apply_plan, rollback_backup
import haoyue_optimizer.core.planner as planner_module
from haoyue_optimizer.core.planner import build_plan
from haoyue_optimizer.core.power import FakePowerBackend, PowerCfgSetAction
from haoyue_optimizer.core.registry import FakeRegistryBackend, RegistrySetAction
from haoyue_optimizer.core.report import export_report
from haoyue_optimizer.core.scheduled_task import FakeScheduledTaskBackend, ScheduledTaskSetEnabledAction
from haoyue_optimizer.core.service import FakeServiceBackend, ServiceNotModifiable, ServiceStartTypeAction
from haoyue_optimizer.core.subprocess_action import FakeSubprocessBackend
from haoyue_optimizer.core.validation import validate_plan_for_apply
from haoyue_optimizer.optimizations.catalog import get_optimizations
from haoyue_optimizer.optimizations.gaming import mmcss_path_violations
from haoyue_optimizer.ui.scan import classify_action

_FAKE_HW = {"is_intel_hybrid": False, "is_amd": False, "is_laptop": False}


class RegistryActionTests(unittest.TestCase):
    def test_registry_action_backup_apply_verify_and_rollback(self):
        backend = FakeRegistryBackend()
        backend.write("HKCU", "Software\\HYTest", "Enabled", 1, "dword")
        action = RegistrySetAction("HKCU", "Software\\HYTest", "Enabled", 0, "dword")

        before = action.current(backend)
        self.assertEqual(before["value"], 1)
        self.assertTrue(before["exists"])

        backup = action.apply(backend)
        self.assertEqual(backend.read("HKCU", "Software\\HYTest", "Enabled")["value"], 0)
        self.assertEqual(action.verify(backend)["status"], "passed")

        action.rollback(backend, backup["before"])
        restored = backend.read("HKCU", "Software\\HYTest", "Enabled")
        self.assertEqual(restored["value"], 1)
        self.assertEqual(restored["value_type"], "dword")

    def test_ntfs_last_access_requires_explicit_disabled_encoding(self):
        action = next(
            action
            for item in get_optimizations()
            if item.id == "disable_last_access_update"
            for action in item.actions
        )

        system_managed = FakeRegistryBackend()
        system_managed.write(
            "HKLM",
            r"SYSTEM\CurrentControlSet\Control\FileSystem",
            "NtfsDisableLastAccessUpdate",
            0x80000002,
            "dword",
        )
        self.assertEqual(action.verify(system_managed)["status"], "failed")

        action.apply(system_managed)
        current = action.current(system_managed)
        self.assertEqual(current["value"], 0x80000003)
        self.assertEqual(action.verify(system_managed)["status"], "passed")
        self.assertEqual(
            classify_action({
                "type": action.action_type,
                "current": current,
                "desired": action.desired(),
            }),
            "applied",
        )

        disabled = FakeRegistryBackend()
        disabled.write(
            "HKLM",
            r"SYSTEM\CurrentControlSet\Control\FileSystem",
            "NtfsDisableLastAccessUpdate",
            0x80000003,
            "dword",
        )
        self.assertEqual(action.verify(disabled)["status"], "passed")


class ServiceActionTests(unittest.TestCase):
    def test_service_action_backup_apply_verify_and_rollback(self):
        backend = FakeServiceBackend()
        backend.add_service("DiagTrack", start_type="auto", running=True)
        action = ServiceStartTypeAction("DiagTrack", "disabled", stop=True)

        backup = action.apply(backend)
        self.assertEqual(backend.get("DiagTrack")["start_type"], "disabled")
        self.assertFalse(backend.get("DiagTrack")["running"])
        self.assertEqual(action.verify(backend)["status"], "passed")

        action.rollback(backend, backup["before"])
        self.assertEqual(backend.get("DiagTrack")["start_type"], "auto")
        self.assertTrue(backend.get("DiagTrack")["running"])

    def test_store_safe_guard_blocks_protected_services_case_insensitively(self):
        for svc in ("WUAUSERV", "InstallService", "RmSvc", "BthHFSrv", "RasMan", "Spooler", "TabletInputService", "vgc"):
            backend = FakeServiceBackend()
            backend.add_service(svc, start_type="manual", running=True)
            action = ServiceStartTypeAction(svc, "disabled", stop=True)
            backup = action.apply(backend)
            self.assertEqual(backup["verify"]["status"], "blocked", svc)
            self.assertEqual(backend.get(svc)["start_type"], "manual", svc)


class UnifiedCatalogRegressionTests(unittest.TestCase):
    def test_single_unified_preset_only(self):
        self.assertEqual(list(PRESETS.keys()), [DEFAULT_PRESET])
        optimizations = get_optimizations()
        self.assertTrue(optimizations)
        for item in optimizations:
            self.assertEqual(item.preset, DEFAULT_PRESET, item.id)

    def test_catalog_ids_and_action_ids_are_unique(self):
        optimizations = get_optimizations()
        ids = [item.id for item in optimizations]
        self.assertEqual(len(ids), len(set(ids)))
        action_ids = [action.action_id for item in optimizations for action in item.actions]
        self.assertEqual(len(action_ids), len(set(action_ids)))

    def test_mmcss_uses_correct_windows_nt_path_across_catalog(self):
        actions = [action for item in get_optimizations() for action in item.actions]
        mmcss_actions = [a for a in actions if r"Multimedia\SystemProfile" in getattr(a, "target", "")]
        self.assertTrue(mmcss_actions)
        self.assertEqual(mmcss_path_violations(actions), [])

    def test_delivery_optimization_uses_http_only_zero(self):
        do_item = next(item for item in get_optimizations() if item.id == "disable_delivery_optimization")
        self.assertEqual(do_item.actions[0].desired()["value"], 0)

    def test_no_legacy_bugs_or_protected_service_disables_in_catalog(self):
        protected_lower = {s.casefold() for s in STORE_SAFE_PROTECTED_SERVICES}
        for item in get_optimizations():
            for action in item.actions:
                if action.action_type == "service_start_type":
                    self.assertNotIn(action.name.casefold(), protected_lower, f"Protected service in catalog: {action.name}")
                if action.action_type == "registry_set":
                    target_lower = action.target.casefold()
                    self.assertNotIn("lsass.exe", target_lower)
                    self.assertNotIn("mousedataqueuesize", target_lower)
                    self.assertNotIn("autorestartshell", target_lower)
                    self.assertNotIn("timeoutvalue", target_lower)

    def test_apply_and_rollback_unified_plan(self):
        registry = FakeRegistryBackend()
        services = FakeServiceBackend()
        tasks = FakeScheduledTaskBackend()
        power = FakePowerBackend(active_scheme="scheme-a")
        subprocess_backend = FakeSubprocessBackend()

        registry.write("HKCU", r"System\GameConfigStore", "GameDVR_Enabled", 1, "dword")
        services.add_service("DiagTrack", start_type="auto", running=True)
        tasks.add_task(r"\Microsoft\Windows\Application Experience\Microsoft Compatibility Appraiser", enabled=True)

        plan = build_plan(
            DEFAULT_PRESET,
            registry_backend=registry,
            service_backend=services,
            task_backend=tasks,
            power_backend=power,
            subprocess_backend=subprocess_backend,
            hw_context=_FAKE_HW,
        )
        backup = apply_plan(
            plan,
            registry_backend=registry,
            service_backend=services,
            task_backend=tasks,
            power_backend=power,
            subprocess_backend=subprocess_backend,
            write_file=False,
        )

        self.assertEqual(registry.read("HKCU", r"System\GameConfigStore", "GameDVR_Enabled")["value"], 0)
        self.assertEqual(services.get("DiagTrack")["start_type"], "disabled")
        self.assertFalse(tasks.get(r"\Microsoft\Windows\Application Experience\Microsoft Compatibility Appraiser")["enabled"])

        rollback_backup(
            backup,
            registry_backend=registry,
            service_backend=services,
            task_backend=tasks,
            power_backend=power,
            subprocess_backend=subprocess_backend,
        )

        self.assertEqual(registry.read("HKCU", r"System\GameConfigStore", "GameDVR_Enabled")["value"], 1)
        self.assertEqual(services.get("DiagTrack")["start_type"], "auto")
        self.assertTrue(tasks.get(r"\Microsoft\Windows\Application Experience\Microsoft Compatibility Appraiser")["enabled"])


class StoreSafeRepairTests(unittest.TestCase):
    def test_repair_default_start_types_use_backend_vocabulary(self):
        self.assertLessEqual(set(STORE_SAFE_DEFAULT_START_TYPES.values()), {"auto", "manual"})

    def test_repair_plan_restores_disabled_store_service(self):
        backend = FakeServiceBackend()
        backend.add_service("wuauserv", start_type="disabled", running=False)
        backend.add_service("BITS", start_type="manual", running=False)

        plan, actions = planner_module.build_store_safe_repair_plan(service_backend=backend)
        summary = validate_plan_for_apply(plan)

        self.assertEqual(summary["item_count"], 1)
        self.assertEqual(plan["items"][0]["actions"][0]["target"], "wuauserv")

        backup = apply_plan(plan, service_backend=backend, additional_actions=actions, write_file=False)
        self.assertEqual(backend.get("wuauserv")["start_type"], "manual")
        rollback_backup(backup, service_backend=backend)
        self.assertEqual(backend.get("wuauserv")["start_type"], "disabled")


class CliSmokeTests(unittest.TestCase):
    def test_cli_plan_outputs_json_for_default_preset(self):
        result = subprocess.run(
            [sys.executable, "-m", "haoyue_optimizer.main", "plan"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=ROOT,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["preset"], DEFAULT_PRESET)
        self.assertTrue(payload["items"])

    def test_cli_presets_and_doctor_are_read_only(self):
        for command in (["presets"], ["doctor"]):
            result = subprocess.run(
                [sys.executable, "-m", "haoyue_optimizer.main", *command],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=ROOT,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(result.stdout.strip())


if __name__ == "__main__":
    unittest.main()
