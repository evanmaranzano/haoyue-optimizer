"""Hardware detection and Store/Vanguard/Tailscale-safe compatibility guards.

Centralizes hardware-capability queries and the protected service list
so that every other module can import them without circular dependencies.
"""

from __future__ import annotations

import shutil
import subprocess

_PS_EXE = shutil.which("pwsh") or shutil.which("powershell") or "powershell"


def powershell_exe() -> str:
    """Return the preferred PowerShell executable (pwsh 7 when available)."""
    return _PS_EXE


def decode_output(
    data: bytes | bytearray | None,
    errors: str = "replace",
    encoding: str | None = None,
) -> str:
    """Decode Windows command output.

    When ``encoding`` is given (for example ``"gbk"`` for the fixed OEM code
    page of a specific command such as powercfg), decode with exactly that
    encoding and fall back to latin-1 with ``errors`` for undecodable bytes.

    Without ``encoding``, the unknown-output heuristic used by the rest of the
    codebase applies: UTF-8 first, then the locale ANSI code page (mbcs), then
    GBK, and finally latin-1. The heuristic is only for outputs whose encoding
    is not known in advance; known fixed encodings must pass ``encoding=``.
    """
    if not data:
        return ""
    raw = bytes(data)
    if encoding is not None:
        try:
            # Strict first: errors="replace" here would mask undecodable
            # bytes (producing U+FFFD) and never reach the latin-1 fallback.
            return raw.decode(encoding, errors="strict")
        except (LookupError, UnicodeDecodeError):
            return raw.decode("latin-1", errors=errors)
    for candidate in ("utf-8", "mbcs", "gbk"):
        try:
            return raw.decode(candidate)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("latin-1", errors=errors)

# ── Protected services (never disable or stop) ─────────────────
# Enforced in core.service before any service write.

STORE_SAFE_PROTECTED_SERVICES: set[str] = {
    # Microsoft Store core
    "AppXSvc",
    "ClipSVC",
    "LicenseManager",
    "InstallService",
    # Store / update / download / package path
    "wuauserv",
    "UsoSvc",
    "WaaSMedicSvc",
    "BITS",
    "DoSvc",
    "CryptSvc",
    "TrustedInstaller",
    # UWP / WinRT / app-model infrastructure
    "StateRepository",
    "SystemEventsBroker",
    "TimeBrokerSvc",
    "BrokerInfrastructure",
    "TokenBroker",
    "NcbService",
    "WpnService",
    "WpnUserService",
    "UserManager",
    "ProfSvc",
    "SENS",
    "EventSystem",
    # Storage & Store optional infrastructure
    "StorSvc",
    "AppReadiness",
    "PushToInstall",
    # Security / firewall / reliability
    "wscsvc",
    "EventLog",
    "BFE",
    "MpsSvc",
    # VPN / Tailscale / Bluetooth audio / Radio / Print-to-PDF / IME / Anti-Cheat
    "RasMan",
    "RmSvc",
    "BthHFSrv",
    "Spooler",
    "TabletInputService",
    "XblAuthManager",
    "vgc",
    "vgk",
}

# Preferred start types for repair operations (auto / manual only).
STORE_SAFE_DEFAULT_START_TYPES: dict[str, str] = {
    "AppXSvc": "manual",
    "ClipSVC": "manual",
    "LicenseManager": "manual",
    "InstallService": "manual",
    "wuauserv": "manual",
    "UsoSvc": "manual",
    "WaaSMedicSvc": "manual",
    "BITS": "manual",
    "DoSvc": "auto",
    "CryptSvc": "auto",
    "TrustedInstaller": "manual",
    "StateRepository": "manual",
    "SystemEventsBroker": "auto",
    "TimeBrokerSvc": "manual",
    "BrokerInfrastructure": "auto",
    "TokenBroker": "manual",
    "NcbService": "manual",
    "WpnService": "auto",
    "WpnUserService": "manual",
    "UserManager": "auto",
    "ProfSvc": "auto",
    "SENS": "auto",
    "EventSystem": "auto",
    "StorSvc": "auto",
    "AppReadiness": "manual",
    "PushToInstall": "manual",
    "wscsvc": "auto",
    "EventLog": "auto",
    "BFE": "auto",
    "MpsSvc": "auto",
    "RasMan": "manual",
    "RmSvc": "manual",
    "BthHFSrv": "manual",
    "Spooler": "auto",
    "TabletInputService": "manual",
    "XblAuthManager": "manual",
}

# Services that may legitimately not exist on the current machine.
OPTIONAL_SERVICES_MAY_NOT_EXIST: set[str] = {
    "GeoSvc",
    "BthHFSrv",
    "ContactDataSvc",
    "NfcService",
    "TabletInputService",
    "GpuEnergyDrv",
    "XblAuthManager",
    "XblGameSave",
    "XboxNetApiSvc",
    "XboxGipSvc",
    "MapsBroker",
    "RemoteRegistry",
    "Fax",
    "PhoneSvc",
    "TapiSrv",
    "WbioSrvc",
    "RmSvc",
    "lfsvc",
    "SensrSvc",
    "SensorDataService",
    "SCardSvr",
    "ScDeviceEnum",
    "RetailDemo",
    "WalletService",
    "wisvc",
    "WdiServiceHost",
    "WdiSystemHost",
    "dmwappushservice",
    "SEMgrSvc",
    "TrkWks",
    "SSDPSRV",
    "upnphost",
    "SessionEnv",
    "RpcLocator",
    "UmRdpService",
    "RasAuto",
    "RasMan",
    "PrintNotify",
    "WSAIFabricSvc",
    "SysMain",
}


def get_cpu_vendor() -> str:
    try:
        result = subprocess.run(
            [_PS_EXE, "-Command", "(Get-CimInstance Win32_Processor).Manufacturer"],
            capture_output=True, text=True, encoding="utf-8", errors="ignore",
        )
        return result.stdout.strip()
    except Exception:
        return ""


def get_cpu_topology() -> dict:
    try:
        result = subprocess.run(
            [
                _PS_EXE, "-Command",
                "$c=Get-CimInstance Win32_Processor; "
                "Write-Host \"$($c.NumberOfCores) $($c.NumberOfLogicalProcessors) $($c.Manufacturer)\"",
            ],
            capture_output=True, text=True, encoding="utf-8", errors="ignore",
        )
        parts = result.stdout.strip().split()
        if len(parts) < 3:
            return {"vendor": "", "cores": 0, "logical_processors": 0, "is_hybrid": False}
        cores = int(parts[0])
        logical = int(parts[1])
        vendor = parts[2]
        is_hybrid = vendor == "GenuineIntel" and _has_intel_hetero_policy()
        return {"vendor": vendor, "cores": cores, "logical_processors": logical, "is_hybrid": is_hybrid}
    except Exception:
        return {"vendor": "", "cores": 0, "logical_processors": 0, "is_hybrid": False}


def is_intel_hybrid_cpu() -> bool:
    topo = get_cpu_topology()
    return topo["vendor"] == "GenuineIntel" and topo["is_hybrid"]


def is_amd_cpu() -> bool:
    vendor = get_cpu_vendor()
    return vendor == "AuthenticAMD" if vendor else False


def is_laptop() -> bool:
    try:
        result = subprocess.run(
            [_PS_EXE, "-Command",
             "$c=Get-CimInstance Win32_ComputerSystem; "
             "Write-Output \"$($c.PCSystemType) $($c.PCSystemTypeEx)\""],
            capture_output=True, text=True, encoding="utf-8", errors="ignore",
        )
        values = [int(value) for value in result.stdout.split()[:2]]
        if not values:
            return False
        system_type = values[0]
        system_type_ex = values[1] if len(values) > 1 else 0
        return system_type == 2 or system_type_ex in {2, 8}
    except Exception:
        return False


def _has_intel_hetero_policy() -> bool:
    try:
        result = subprocess.run(
            ["powercfg", "/query", "SCHEME_CURRENT",
             "54533251-82be-4824-96c1-47b60b740d00",
             "7f2f5cfa-f10c-4823-b5e1-e93ae85f46b5"],
            capture_output=True,
        )
        return "0x" in decode_output(result.stdout).lower()
    except Exception:
        return False


def is_service_disabled(start_type: str | int | None) -> bool:
    if start_type is None:
        return False
    s = str(start_type).lower().strip()
    return s in {"disabled", "disable", "4"}
