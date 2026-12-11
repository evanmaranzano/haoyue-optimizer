from __future__ import annotations

from haoyue_optimizer.core.models import Optimization
from haoyue_optimizer.core.service import ServiceStartTypeAction


def get_optimizations() -> list[Optimization]:
    return [
        Optimization(
            id="disable_telemetry_and_idle_services",
            title="禁用遥测与确认无副作用的闲置服务（Store/蓝牙/VPN/打印/反作弊全受保护）",
            category="services",
            preset="default",
            risk="green",
            evidence="high",
            benefit=[
                "禁用 DiagTrack、WerSvc、MapsBroker、RetailDemo、Fax、RemoteRegistry、WSAIFabricSvc、SysMain",
                "彻底移除旧版误禁 XblAuthManager、RmSvc、BthHFSrv、RasMan、TabletInputService 的隐患",
            ],
            side_effects=["遥测日志、错误报告、离线地图、传真、SysMain 及 Windows AI 后台服务停用"],
            legacy_ids=["svc_safe", "mapsbroker", "superfetch"],
            requires_admin=True,
            actions=[
                ServiceStartTypeAction("DiagTrack", "disabled", stop=True),
                ServiceStartTypeAction("WerSvc", "disabled", stop=True),
                ServiceStartTypeAction("MapsBroker", "disabled", stop=True),
                ServiceStartTypeAction("RetailDemo", "disabled", stop=True),
                ServiceStartTypeAction("Fax", "disabled", stop=True),
                ServiceStartTypeAction("RemoteRegistry", "disabled", stop=True),
                ServiceStartTypeAction("WSAIFabricSvc", "disabled", stop=True),
                ServiceStartTypeAction("SysMain", "disabled", stop=True),
            ],
        ),
    ]
