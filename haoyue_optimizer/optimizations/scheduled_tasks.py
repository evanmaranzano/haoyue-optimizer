from __future__ import annotations

from haoyue_optimizer.core.models import Optimization
from haoyue_optimizer.core.scheduled_task import ScheduledTaskSetEnabledAction


def get_optimizations() -> list[Optimization]:
    return [
        Optimization(
            id="disable_telemetry_scheduled_tasks",
            title="禁用兼容性评估与 CEIP 遥测计划任务",
            category="privacy",
            preset="default",
            risk="green",
            evidence="high",
            benefit=["停用 CompatTelRunner、CEIP Consolidator/UsbCeip 与错误报告队列任务，降低空闲 CPU/磁盘占用"],
            side_effects=["遥测与崩溃报告计划任务不再定时触发"],
            legacy_ids=["telemetry_full", "disable_bg_tasks"],
            actions=[
                ScheduledTaskSetEnabledAction(r"\Microsoft\Windows\Application Experience\Microsoft Compatibility Appraiser", enabled=False),
                ScheduledTaskSetEnabledAction(r"\Microsoft\Windows\Customer Experience Improvement Program\Consolidator", enabled=False),
                ScheduledTaskSetEnabledAction(r"\Microsoft\Windows\Customer Experience Improvement Program\UsbCeip", enabled=False),
                ScheduledTaskSetEnabledAction(r"\Microsoft\Windows\Windows Error Reporting\QueueReporting", enabled=False),
            ],
        ),
    ]
