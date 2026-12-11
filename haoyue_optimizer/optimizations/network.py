from __future__ import annotations

from haoyue_optimizer.core.models import Optimization
from haoyue_optimizer.core.registry import RegistrySetAction


def get_optimizations() -> list[Optimization]:
    return [
        Optimization(
            id="disable_llmnr",
            title="禁用 LLMNR 链路本地多播广播（保留 Tailscale / DNS / VPN 完整可用）",
            category="network",
            preset="default",
            risk="green",
            evidence="high",
            benefit=["减少局域网无用广播与名称解析投毒攻击面，不影响 Tailscale 组网与局域网共享"],
            side_effects=["无 DNS 的纯局域网多播主机名发现停用"],
            actions=[
                RegistrySetAction("HKLM", r"SOFTWARE\Policies\Microsoft\Windows NT\DNSClient", "EnableMulticast", 0, "dword"),
            ],
        ),
    ]
