from __future__ import annotations

from haoyue_optimizer.core.models import Optimization
from haoyue_optimizer.core.registry import RegistrySetAction


def get_optimizations() -> list[Optimization]:
    return [
        Optimization(
            id="configure_windows_update_pro",
            title="Windows 更新专业版稳健策略（仅通知下载 + 禁自动覆盖驱动 + 延迟大版本更新）",
            category="system",
            preset="default",
            risk="green",
            evidence="high",
            benefit=[
                "融合 Chris Titus WinUtil 推荐策略：保留 wuauserv 保障商店可用",
                "禁止 Windows Update 静默覆盖显卡/硬件驱动，功能更新延迟 365 天，质量补丁延迟 4 天防翻车",
            ],
            side_effects=["系统不再自动后台强更，需在设置中手动确认下载更新"],
            actions=[
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU", "NoAutoUpdate", 0, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU", "AUOptions", 2, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate", "ExcludeWUDriversInQualityUpdate", 1, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate", "DeferFeatureUpdates", 1, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate", "DeferFeatureUpdatesPeriodInDays", 365, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate", "DeferQualityUpdates", 1, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate", "DeferQualityUpdatesPeriodInDays", 4, "dword"),
            ],
        ),
        Optimization(
            id="optimize_win11_ui_dev_ux",
            title="优化 Win11 桌面与开发体验（禁小组件、显示扩展名、任务栏结束任务、无启动延迟）",
            category="system",
            preset="default",
            risk="green",
            evidence="high",
            benefit=[
                "禁用小组件后台进程，资源管理器显示文件扩展名",
                "开启任务栏右键“结束任务”，取消登录后启动项延迟",
            ],
            side_effects=["任务栏不再显示新闻与小组件，开始菜单隐藏推荐项"],
            legacy_ids=["startup_delay"],
            actions=[
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Dsh", "AllowNewsAndInterests", 0, "dword"),
                RegistrySetAction("HKCU", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "HideFileExt", 0, "dword"),
                RegistrySetAction("HKCU", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "Start_IrisRecommendations", 0, "dword"),
                RegistrySetAction("HKCU", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "Start_TrackProgs", 0, "dword"),
                RegistrySetAction("HKCU", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced\TaskbarDeveloperSettings", "TaskbarEndTask", 1, "dword"),
                RegistrySetAction("HKCU", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Serialize", "StartupDelayInMSec", 0, "dword"),
            ],
        ),
        Optimization(
            id="disable_fast_startup",
            title="关闭系统快速启动（HiberbootEnabled=0）",
            category="system",
            preset="default",
            risk="green",
            evidence="high",
            benefit=["彻底关机释放内核与驱动状态，避免双系统/热插拔/长运行异常"],
            side_effects=["冷开机时间略增数秒（验证需测关机再开机，而非重启）"],
            requires_reboot=True,
            actions=[
                RegistrySetAction("HKLM", r"SYSTEM\CurrentControlSet\Control\Session Manager\Power", "HiberbootEnabled", 0, "dword"),
            ],
        ),
    ]
