from __future__ import annotations

from haoyue_optimizer.core.models import Optimization
from haoyue_optimizer.core.registry import RegistrySetAction


def get_optimizations() -> list[Optimization]:
    return [
        Optimization(
            id="disable_gamedvr",
            title="禁用 Game DVR 后台录屏并保留 Game Mode",
            category="gaming",
            preset="default",
            risk="green",
            evidence="high",
            benefit=["关闭后台录屏与 Game Bar 弹窗干扰，兼容 OBS 捕获与《无畏契约》，同时保留 Game Mode"],
            side_effects=["Xbox Game Bar 后台录制与截图功能不可用"],
            legacy_ids=["gamedvr", "gamedvr_policy", "gamemode"],
            actions=[
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\GameDVR", "AllowGameDVR", 0, "dword"),
                RegistrySetAction("HKCU", r"System\GameConfigStore", "GameDVR_Enabled", 0, "dword"),
                RegistrySetAction("HKCU", r"SOFTWARE\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled", 0, "dword"),
                RegistrySetAction("HKCU", r"SOFTWARE\Microsoft\GameBar", "AllowAutoGameMode", 1, "dword"),
                RegistrySetAction("HKCU", r"SOFTWARE\Microsoft\GameBar", "AutoGameModeEnabled", 1, "dword"),
                RegistrySetAction("HKCU", r"SOFTWARE\Microsoft\GameBar", "ShowStartupPanel", 0, "dword"),
                RegistrySetAction("HKCU", r"SOFTWARE\Microsoft\GameBar", "ShowGameBarTips", 0, "dword"),
            ],
        ),
        Optimization(
            id="optimize_mmcss_gaming",
            title="优化 MMCSS 游戏低延迟调度与网络节流（已修复 Windows NT 注册表路径）",
            category="gaming",
            preset="default",
            risk="green",
            evidence="medium",
            benefit=[
                "修复旧版漏写 NT 导致的无效写入，正确设置 NetworkThrottlingIndex 与 SystemResponsiveness=10",
                "提升 Tasks\\Games 调度与 GPU 优先级",
            ],
            side_effects=["多媒体调度更偏向游戏前台低延迟"],
            legacy_ids=["mmcss_games", "net_throttle"],
            requires_admin=True,
            requires_reboot=True,
            actions=[
                RegistrySetAction("HKLM", r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile", "NetworkThrottlingIndex", 0xFFFFFFFF, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile", "SystemResponsiveness", 10, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games", "GPU Priority", 8, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games", "Priority", 6, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games", "Scheduling Category", "High", "sz"),
                RegistrySetAction("HKLM", r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games", "SFIO Priority", "High", "sz"),
            ],
        ),
        Optimization(
            id="optimize_gaming_input",
            title="优化游戏键鼠输入（关鼠标加速与粘滞键弹窗，保留默认高回报率队列）",
            category="gaming",
            preset="default",
            risk="green",
            evidence="high",
            benefit=[
                "关闭鼠标加速（提高指针精确度）与连按 Shift 粘滞键弹窗",
                "移除旧版缩小 MouseDataQueueSize=16 的 Bug，兼容 1000Hz-8000Hz 高回报率鼠标",
            ],
            side_effects=["鼠标加速与粘滞键/切换键快捷键提示关闭"],
            legacy_ids=["sticky_keys", "toggle_keys", "mouse_opt"],
            requires_admin=False,
            actions=[
                RegistrySetAction("HKCU", r"Control Panel\Mouse", "MouseSpeed", "0", "sz"),
                RegistrySetAction("HKCU", r"Control Panel\Mouse", "MouseThreshold1", "0", "sz"),
                RegistrySetAction("HKCU", r"Control Panel\Mouse", "MouseThreshold2", "0", "sz"),
                RegistrySetAction("HKCU", r"Control Panel\Accessibility\StickyKeys", "Flags", "506", "sz"),
                RegistrySetAction("HKCU", r"Control Panel\Accessibility\ToggleKeys", "Flags", "58", "sz"),
            ],
        ),
    ]
