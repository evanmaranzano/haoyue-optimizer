from __future__ import annotations

import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import haoyue_optimizer.core.registry as registry_module
import haoyue_optimizer.core.scheduled_task as scheduled_task_module
from haoyue_optimizer.core.backup import read_backup, write_backup
from haoyue_optimizer.core.executor import apply_plan, rollback_backup
from haoyue_optimizer.core.planner import build_plan
from haoyue_optimizer.core.power import FakePowerBackend, parse_power_values
from haoyue_optimizer.core.registry import FakeRegistryBackend
from haoyue_optimizer.core.scheduled_task import (
    FakeScheduledTaskBackend,
    ScheduledTaskSetEnabledAction,
    WindowsScheduledTaskBackend,
)
from haoyue_optimizer.core.service import FakeServiceBackend, _START_TO_REG, _START_TYPE_TO_SC
from haoyue_optimizer.core.subprocess_action import FakeSubprocessBackend, SubprocessAction
from haoyue_optimizer.optimizations.disk import get_optimizations as disk_optimizations

_FAKE_HW = {"is_intel_hybrid": False, "is_amd": False, "is_laptop": False}


def _backends():
    return {
        "registry_backend": FakeRegistryBackend(),
        "service_backend": FakeServiceBackend(),
        "task_backend": FakeScheduledTaskBackend(),
        "power_backend": FakePowerBackend(active_scheme="scheme-a"),
        "subprocess_backend": FakeSubprocessBackend(),
    }


class RollbackErrorIsolationTests(unittest.TestCase):
    def test_one_failing_rollback_does_not_stop_the_rest(self):
        rows = {action.name: action for optimization in disk_optimizations() for action in optimization.actions}
        eight_dot_three = rows["NtfsDisable8dot3NameCreation"]
        last_access = rows["NtfsDisableLastAccessUpdate"]

        class ExplodingRegistry(FakeRegistryBackend):
            def write(self, root, path, name, value, value_type):
                if name == "NtfsDisable8dot3NameCreation":
                    raise KeyError("simulated rollback failure")
                super().write(root, path, name, value, value_type)

        backend = ExplodingRegistry()
        backup = {
            "items": [{
                "actions": [
                    {
                        "action_id": last_access.action_id,
                        "target": last_access.target,
                        "before": {"exists": True, "value": 0x80000003, "value_type": "dword"},
                        "verify": {"status": "passed"},
                    },
                    {
                        "action_id": eight_dot_three.action_id,
                        "target": eight_dot_three.target,
                        "before": {"exists": True, "value": 0, "value_type": "dword"},
                        "verify": {"status": "passed"},
                    },
                ]
            }]
        }

        result = rollback_backup(backup, registry_backend=backend, **_rest_without_registry())

        self.assertEqual(result["attempted"], 2)
        self.assertEqual(len(result["errors"]), 1)
        self.assertEqual(result["errors"][0]["action_id"], eight_dot_three.action_id)
        self.assertEqual(result["errors"][0]["target"], eight_dot_three.target)
        self.assertIn("simulated rollback failure", result["errors"][0]["error"])
        restored = backend.read("HKLM", r"SYSTEM\CurrentControlSet\Control\FileSystem", "NtfsDisableLastAccessUpdate")
        self.assertEqual(restored["value"], 0x80000003)


def _rest_without_registry():
    fakes = _backends()
    fakes.pop("registry_backend")
    return fakes


class ScheduledTaskStateTests(unittest.TestCase):
    def _get(self, stdout: bytes, returncode: int = 0) -> dict | None:
        def fake_run(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, returncode, stdout, b"")

        with patch.object(scheduled_task_module.subprocess, "run", side_effect=fake_run):
            return WindowsScheduledTaskBackend().get(r"\Microsoft\Windows\Foo")

    def test_english_ready_csv_is_enabled(self):
        self.assertEqual(self._get(b'"\\Microsoft\\Windows\\Foo","2026-12-11 00:00:00","Ready"\r\n'), {"exists": True, "enabled": True})

    def test_chinese_disabled_csv_is_disabled(self):
        row = '"\\Microsoft\\Windows\\Foo","2026-12-11 00:00:00","已禁用"\r\n'.encode("utf-8")
        self.assertEqual(self._get(row), {"exists": True, "enabled": False})

    def test_verbose_idle_time_disabled_does_not_flip_state(self):
        stdout = (
            b'"\\\\Microsoft\\\\Windows\\\\Application Experience\\\\Microsoft Compatibility Appraiser",'
            b'"2026-12-11 00:00:00","Ready"\r\n'
            b"Idle Time: Disabled\r\n"
        )
        self.assertEqual(self._get(stdout), {"exists": True, "enabled": True})

    def test_nonzero_returncode_returns_none(self):
        self.assertIsNone(self._get(b"", returncode=1))


class ScheduledTaskRollbackTests(unittest.TestCase):
    def test_apply_then_rollback_restores_enabled_state(self):
        path = r"\Microsoft\Windows\Application Experience\Microsoft Compatibility Appraiser"
        tasks = FakeScheduledTaskBackend()
        tasks.add_task(path, enabled=True)
        backends = _backends()
        backends["task_backend"] = tasks
        action = ScheduledTaskSetEnabledAction(path, enabled=False)

        plan = {"preset": "default", "items": [{"id": "t", "title": "t", "actions": [{"action_id": action.action_id}]}]}
        backup = apply_plan(plan, write_file=False, **backends)

        self.assertFalse(tasks.get(path)["enabled"])
        action_backup = backup["items"][0]["actions"][0]
        self.assertEqual(action_backup["before"]["enabled"], True)

        rollback_backup(backup, **backends)
        self.assertTrue(tasks.get(path)["enabled"])


class SubprocessVerifyTests(unittest.TestCase):
    def test_missing_verify_cmd_uses_apply_returncode(self):
        action = SubprocessAction("subprocess:test", "target", ["cmd"])
        failed = action.apply(FakeSubprocessBackend(returncode=1))
        passed = action.apply(FakeSubprocessBackend(returncode=0))
        self.assertEqual(failed["verify"]["status"], "failed")
        self.assertEqual(passed["verify"]["status"], "passed")

    def test_executor_keeps_apply_provided_verify(self):
        action = SubprocessAction("subprocess:test", "target", ["cmd"])
        plan = {"items": [{"id": "x", "title": "x", "actions": [{"action_id": action.action_id}]}]}
        backends = _backends()
        backends["subprocess_backend"] = FakeSubprocessBackend(returncode=1)

        backup = apply_plan(plan, additional_actions={action.action_id: action}, write_file=False, **backends)

        self.assertEqual(backup["items"][0]["actions"][0]["verify"]["status"], "failed")


class RegistryValueTypeTests(unittest.TestCase):
    def test_value_type_mapping_covers_extended_types(self):
        for name in ("dword", "sz", "binary", "expand_sz", "multi_sz", "qword"):
            self.assertIn(name, registry_module._VALUE_TYPES)
            self.assertEqual(registry_module._kind_to_name(registry_module._VALUE_TYPES[name]), name)

    def test_binary_roundtrip_uses_hex_strings(self):
        raw = b"\xde\xad\xbe\xef"
        self.assertEqual(registry_module._decode_value(raw, registry_module._REG_BINARY), "deadbeef")
        self.assertEqual(registry_module._encode_binary("deadbeef"), raw)
        self.assertEqual(registry_module._encode_binary(bytearray(raw)), raw)

    def test_backup_serializes_raw_bytes_as_hex(self):
        with TemporaryDirectory() as tmp:
            path = write_backup({"value": b"\x01\x02"}, backup_dir=Path(tmp))
            self.assertEqual(read_backup(path)["value"], "0102")


class ServiceStartTypeMappingTests(unittest.TestCase):
    def test_all_five_start_types_have_both_mappings(self):
        expected_reg = {"boot": 0, "system": 1, "auto": 2, "manual": 3, "disabled": 4}
        self.assertEqual(_START_TO_REG, expected_reg)
        for name in expected_reg:
            self.assertIn(name, _START_TYPE_TO_SC)
        self.assertEqual(_START_TYPE_TO_SC["manual"], "demand")


class PowerParseTests(unittest.TestCase):
    def test_chinese_output(self):
        text = (
            "    当前交流电源设置索引: 0x0000001e\n"
            "    当前直流电源设置索引: 0x0000000a\n"
        )
        self.assertEqual(parse_power_values(text), {"ac": 0x1E, "dc": 0x0A})

    def test_english_output(self):
        text = (
            "      Current AC Power Setting Index: 0x00000000\n"
            "      Current DC Power Setting Index: 0x00000005\n"
        )
        self.assertEqual(parse_power_values(text), {"ac": 0, "dc": 5})


class PlannerMissingTargetTests(unittest.TestCase):
    def test_missing_services_are_skipped(self):
        services = FakeServiceBackend()
        services.add_service("DiagTrack", start_type="auto", running=True)
        backends = _backends()
        backends["service_backend"] = services

        plan = build_plan(hw_context=_FAKE_HW, **backends)

        service_item = next(item for item in plan["items"] if item["id"] == "disable_telemetry_and_idle_services")
        self.assertEqual([action["target"] for action in service_item["actions"]], ["DiagTrack"])
        all_targets = [action["target"] for item in plan["items"] for action in item["actions"]]
        self.assertNotIn("Fax", all_targets)
        self.assertNotIn("WSAIFabricSvc", all_targets)

    def test_item_with_all_targets_missing_is_omitted(self):
        plan = build_plan(hw_context=_FAKE_HW, **_backends())
        item_ids = {item["id"] for item in plan["items"]}
        self.assertNotIn("disable_telemetry_and_idle_services", item_ids)
        self.assertNotIn("disable_telemetry_scheduled_tasks", item_ids)


if __name__ == "__main__":
    unittest.main()
