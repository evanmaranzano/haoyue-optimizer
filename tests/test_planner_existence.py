from __future__ import annotations

import unittest
from pathlib import Path

import haoyue_optimizer.core.planner as planner_module
from haoyue_optimizer.core.planner import build_plan
from haoyue_optimizer.core.power import FakePowerBackend
from haoyue_optimizer.core.registry import FakeRegistryBackend
from haoyue_optimizer.core.scheduled_task import FakeScheduledTaskBackend, ScheduledTaskSetEnabledAction
from haoyue_optimizer.core.service import FakeServiceBackend, ServiceStartTypeAction
from haoyue_optimizer.core.subprocess_action import FakeSubprocessBackend

_FAKE_HW = {"is_intel_hybrid": False, "is_amd": False, "is_laptop": False}


class PlannerExistenceContractTests(unittest.TestCase):
    def test_actions_declare_existence_requirement(self):
        self.assertTrue(ServiceStartTypeAction("X", "manual").requires_existence)
        self.assertTrue(ScheduledTaskSetEnabledAction("\\X", enabled=False).requires_existence)

    def test_planner_uses_declared_flag_not_hardcoded_type_set(self):
        source = Path(planner_module.__file__).read_text(encoding="utf-8")
        self.assertIn("requires_existence", source)
        self.assertNotIn('{"service_start_type", "scheduled_task_enabled"}', source)

    def test_missing_service_and_task_targets_are_skipped(self):
        plan = build_plan(
            registry_backend=FakeRegistryBackend(),
            service_backend=FakeServiceBackend(),
            task_backend=FakeScheduledTaskBackend(),
            power_backend=FakePowerBackend(active_scheme="scheme-a"),
            subprocess_backend=FakeSubprocessBackend(),
            hw_context=_FAKE_HW,
        )
        for item in plan["items"]:
            for action in item["actions"]:
                self.assertNotIn(action["type"], {"service_start_type", "scheduled_task_enabled"}, item["id"])


if __name__ == "__main__":
    unittest.main()
