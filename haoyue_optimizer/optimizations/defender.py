from __future__ import annotations

from haoyue_optimizer.core.models import Optimization
from haoyue_optimizer.core.registry import RegistrySetAction


def get_optimizations() -> list[Optimization]:
    return [
        Optimization(
            id="disable_defender_policies",
            title="完全关闭 Windows Defender 与 SmartScreen 策略（需先关篡改保护）",
            category="defender",
            preset="default",
            risk="yellow",
            evidence="high",
            benefit=[
                "关闭 Defender 实时监控、行为监控、下载扫描、云上报与安全中心弹窗",
                "关闭系统级 SmartScreen 拦截，减少开发编译与游戏加载开销",
            ],
            side_effects=[
                "运行前需在 Windows 安全中心手动关闭“篡改保护”，否则策略会被拦截",
                "Win11 24H2+ 重启后如 MsMpEng.exe 仍被拉起，建议用火绒等轻量杀软接管",
            ],
            requires_admin=True,
            requires_reboot=True,
            actions=[
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows Defender Security Center\Notifications", "DisableNotifications", 1, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows Defender Security Center\Systray", "HideSystray", 1, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\System", "EnableSmartScreen", 0, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows Defender\Real-Time Protection", "DisableRealtimeMonitoring", 1, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows Defender\Real-Time Protection", "DisableBehaviorMonitoring", 1, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows Defender\Real-Time Protection", "DisableIOAVProtection", 1, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows Defender\Spynet", "SpynetReporting", 0, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows Defender\Spynet", "SubmitSamplesConsent", 2, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows Defender\Reporting", "DisableGenericRePorts", 1, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows Defender\Reporting", "DisableEnhancedNotifications", 1, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows Defender\UX Configuration", "Notification_Suppress", 1, "dword"),
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows Defender\Scan", "LowCpuPriority", 1, "dword"),
            ],
        ),
    ]
