from __future__ import annotations

from haoyue_optimizer.core.models import Optimization
from haoyue_optimizer.core.registry import RegistrySetAction


def get_optimizations() -> list[Optimization]:
    return [
        Optimization(
            id="disable_8_3_filenames",
            title="禁用 NTFS 8.3 短文件名",
            category="disk",
            preset="default",
            risk="green",
            evidence="medium",
            benefit=["减少 NTFS 创建短文件名的额外 I/O 开销（已移除旧版反向开启的 fsutil 命令）"],
            side_effects=["极少数 16 位旧程序依赖的 8.3 短文件名不再自动生成"],
            actions=[
                RegistrySetAction("HKLM", r"SYSTEM\CurrentControlSet\Control\FileSystem", "NtfsDisable8dot3NameCreation", 1, "dword"),
            ],
        ),
        Optimization(
            id="disable_last_access_update",
            title="禁用 NTFS 最后访问时间更新",
            category="disk",
            preset="default",
            risk="green",
            evidence="medium",
            benefit=["减少每次读取文件时的元数据写入开销"],
            side_effects=["文件最后访问时间不再更新"],
            actions=[
                RegistrySetAction(
                    "HKLM",
                    r"SYSTEM\CurrentControlSet\Control\FileSystem",
                    "NtfsDisableLastAccessUpdate",
                    0x80000003,
                    "dword",
                    equivalent_values=(0x80000002, 0x80000003),
                ),
            ],
        ),
    ]
