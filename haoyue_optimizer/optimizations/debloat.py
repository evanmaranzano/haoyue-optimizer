from __future__ import annotations

from haoyue_optimizer.core.compat import powershell_exe
from haoyue_optimizer.core.models import Optimization
from haoyue_optimizer.core.subprocess_action import SubprocessAction

SAFE_BLOAT_PACKAGES = [
    "Microsoft.BingNews",
    "Microsoft.BingWeather",
    "Microsoft.MicrosoftSolitaireCollection",
    "Clipchamp.Clipchamp",
    "Microsoft.WindowsFeedbackHub",
    "Microsoft.GetHelp",
    "Microsoft.Getstarted",
    "Microsoft.Todos",
    "Microsoft.PowerAutomateDesktop",
    "MicrosoftCorporationII.QuickAssist",
]


def get_optimizations() -> list[Optimization]:
    pkg_array = ",".join(f"'{name}'" for name in SAFE_BLOAT_PACKAGES)
    apply_ps = (
        f"@({pkg_array}) | ForEach-Object {{ "
        "Get-AppxPackage -Name $_ -AllUsers -ErrorAction SilentlyContinue | "
        "Remove-AppxPackage -AllUsers -ErrorAction SilentlyContinue }"
    )
    verify_ps = (
        f"$left = @(@({pkg_array}) | ForEach-Object {{ "
        "Get-AppxPackage -Name $_ -AllUsers -ErrorAction SilentlyContinue }}); "
        "if ($left.Count -eq 0) { exit 0 } else { exit 1 }"
    )
    return [
        Optimization(
            id="debloat_safe_uwp_apps",
            title="安全精简预装冗余 UWP 应用（严格保护 Store / Xbox / Winget / 运行库）",
            category="debloat",
            preset="default",
            risk="green",
            evidence="high",
            benefit=[
                "融合 Win11Debloat 安全白名单：仅卸载新闻、天气、纸牌、Clipchamp、反馈中心、入门、快速助手等纯冗余包",
                "绝不触碰 Microsoft Store、VCLibs、UI.Xaml、DesktopAppInstaller、Winget 与 Xbox 组件",
            ],
            side_effects=[
                "卸载的预装 UWP 应用不会随注册表回滚自动重装，如需找回可在微软商店重新下载",
                "系统级卸载，所有用户不可见",
            ],
            requires_admin=True,
            actions=[
                SubprocessAction(
                    action_id="subprocess:debloat_safe_uwp",
                    target="Safe UWP bloatware removal (Store/Xbox/Winget protected)",
                    apply_cmd=[powershell_exe(), "-NoProfile", "-Command", apply_ps],
                    verify_cmd=[powershell_exe(), "-NoProfile", "-Command", verify_ps],
                ),
            ],
        ),
    ]
