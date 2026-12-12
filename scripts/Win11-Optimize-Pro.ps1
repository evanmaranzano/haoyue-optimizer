<#
.SYNOPSIS
    Win11-Optimize-Pro.ps1 (Unified Edition)
    Single-profile, Store-Safe, Vanguard-Safe, Dev & Gaming Windows 11 Pro Optimizer.

.DESCRIPTION
    No safe/aggressive tiers or toggle sprawl -- one unified, deeply audited profile tailored for:
      - Windows 11 Pro (23H2 / 24H2 / 25H2)
      - Full Defender & SmartScreen policy disable (with automatic Tamper Protection check)
      - Competitive gaming & streaming (Valorant/Vanguard, OBS) + Tailscale/VPN + local dev
      - 100% Microsoft Store, Bluetooth Audio, Print-to-PDF, and Clipboard History safe

    Fuses audited best practices from:
      - Chris Titus Tech WinUtil (26.11): Win11 Pro Security Update deferral (365d feature / 4d quality),
        no-driver-overwrite WU policy, Clipboard-safe Activity History trim, clean rollback.
      - Raphire Win11Debloat (2026): Copilot, Recall, Click to Do, WSAIFabricSvc, Edge/Paint/Notepad AI
        cleanup, Search/Ads/Tips/Widgets removal, Explorer dev polish (Taskbar End Task, File Ext).
      - haoyue-optimizer (audited & fixed): Store-Safe hard service guard, -RepairStore repair mode,
        corrected "Windows NT" MMCSS low-latency game scheduling, safe input/storage tuning.

.PARAMETER DryRun
    Preview all actions without modifying the registry, services, or scheduled tasks.
.PARAMETER RepairStore
    One-click repair: restores any disabled Microsoft Store / Windows Update core services
    to Windows defaults and fixes deprecated DODownloadMode=100.
.PARAMETER Restore
    Rolls back to the exact pre-change state using the latest JSON backup snapshot
    (or restores Windows defaults if no snapshot exists).
.PARAMETER BackupFile
    Optional path to a specific JSON snapshot file when using -Restore.
.PARAMETER KeepDefender
    Keep Windows Defender / SmartScreen policy entries untouched (skips the [A] policy block).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Win11-Optimize-Pro.ps1 -DryRun
    powershell -ExecutionPolicy Bypass -File .\Win11-Optimize-Pro.ps1
    powershell -ExecutionPolicy Bypass -File .\Win11-Optimize-Pro.ps1 -RepairStore
    powershell -ExecutionPolicy Bypass -File .\Win11-Optimize-Pro.ps1 -Restore
#>

[CmdletBinding()]
param(
    [switch]$DryRun,
    [switch]$RepairStore,
    [switch]$Restore,
    [switch]$KeepDefender,
    [string]$BackupFile = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$BackupDir = Join-Path $PSScriptRoot "Win11-Optimize-Backups"

# ==============================================================================
# 1. Hard Protection Whitelist (Store, Vanguard, Tailscale, Audio, PDF, IME)
# ==============================================================================
$ProtectedServiceDefaults = [ordered]@{
    # Microsoft Store & UWP Core
    "AppXSvc"              = "Manual"
    "ClipSVC"              = "Manual"
    "LicenseManager"       = "Manual"
    "InstallService"       = "Manual"
    "StateRepository"      = "Manual"
    "TokenBroker"          = "Manual"
    "AppReadiness"         = "Manual"
    "PushToInstall"        = "Manual"
    # Windows Update & Download Pipeline (Required by Store)
    "wuauserv"             = "Manual"
    "UsoSvc"               = "Manual"
    "WaaSMedicSvc"         = "Manual"
    "BITS"                 = "Manual"
    "DoSvc"                = "Automatic"
    "CryptSvc"             = "Automatic"
    "TrustedInstaller"     = "Manual"
    # System / Broker / Storage / Notifications
    "SystemEventsBroker"   = "Automatic"
    "TimeBrokerSvc"        = "Manual"
    "BrokerInfrastructure" = "Automatic"
    "NcbService"           = "Manual"
    "WpnService"           = "Automatic"
    "UserManager"          = "Automatic"
    "ProfSvc"              = "Automatic"
    "SENS"                 = "Automatic"
    "EventSystem"          = "Automatic"
    "StorSvc"              = "Automatic"
    "EventLog"             = "Automatic"
    "wscsvc"               = "Automatic"
    # Firewall / VPN / Tailscale / Bluetooth / Radio / Print-to-PDF / IME / Anti-Cheat
    "BFE"                  = "Automatic"
    "MpsSvc"               = "Automatic"
    "RasMan"               = "Manual"
    "RmSvc"                = "Manual"
    "BthHFSrv"             = "Manual"
    "Spooler"              = "Automatic"
    "TabletInputService"   = "Manual"
    "vgc"                  = "Manual"
    "vgk"                  = "System"
}

$ProtectedServiceSet = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
foreach ($k in $ProtectedServiceDefaults.Keys) { [void]$ProtectedServiceSet.Add($k) }

# ==============================================================================
# 2. Admin Check & OS Detection
# ==============================================================================
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if (-not $isAdmin) {
    Write-Host "[ERROR] Please run this script in an Administrator PowerShell window." -ForegroundColor Red
    exit 1
}

function Get-OSInfo {
    try {
        $cv = Get-ItemProperty -Path "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion" -ErrorAction Stop
        $edition = if ($cv.EditionID) { [string]$cv.EditionID } else { "Unknown" }
        $build   = if ($cv.CurrentBuildNumber) { [int]$cv.CurrentBuildNumber } else { 0 }
        return [PSCustomObject]@{
            Edition = $edition
            Build   = $build
            IsHome  = ($edition -match "Core|Home")
        }
    } catch {
        return [PSCustomObject]@{ Edition = "Unknown"; Build = 0; IsHome = $false }
    }
}

$OS = Get-OSInfo
$Script:ToolVersion = "4.0.1"

# ==============================================================================
# 3. Snapshot Engine & Safe Primitives
# ==============================================================================
$Script:Snapshot = [ordered]@{
    Version   = $Script:ToolVersion
    Timestamp = (Get-Date).ToString("yyyy-MM-ddTHH:mm:ss")
    Windows   = "$($OS.Edition) (Build $($OS.Build))"
    Registry  = New-Object System.Collections.ArrayList
    Services  = New-Object System.Collections.ArrayList
    Tasks     = New-Object System.Collections.ArrayList
}
$Script:SnapshotPath = $null

function Save-Snapshot {
    param([switch]$Announce)
    if ($DryRun) {
        if ($Announce) { Write-Host "  [DRY-RUN] Snapshot write skipped." -ForegroundColor DarkGray }
        return
    }
    if ([string]::IsNullOrWhiteSpace($Script:SnapshotPath)) { return }
    $dir = Split-Path -Parent $Script:SnapshotPath
    if (-not (Test-Path $dir)) {
        New-Item -Path $dir -ItemType Directory -Force | Out-Null
    }
    $tmpPath = "$($Script:SnapshotPath).tmp"
    $Script:Snapshot | ConvertTo-Json -Depth 6 | Set-Content -Path $tmpPath -Encoding UTF8
    Move-Item -Path $tmpPath -Destination $Script:SnapshotPath -Force
    if ($Announce) {
        Write-Host "`n[BACKUP] Snapshot saved: $Script:SnapshotPath" -ForegroundColor Cyan
    }
}

function Get-LatestSnapshotPath {
    if (-not [string]::IsNullOrWhiteSpace($BackupFile)) {
        if (Test-Path $BackupFile) { return $BackupFile }
        throw "BackupFile not found: $BackupFile"
    }
    if (-not (Test-Path $BackupDir)) { return $null }
    $latest = Get-ChildItem -Path $BackupDir -Filter "backup_*.json" -File -ErrorAction SilentlyContinue |
              Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($null -ne $latest) { return $latest.FullName }
    return $null
}

function Record-RegBefore {
    param([string]$Path, [string]$Name)
    $existed = $false; $oldVal = $null; $oldType = $null
    if (Test-Path $Path) {
        try {
            $key = Get-Item -Path $Path -ErrorAction Stop
            if ($key.GetValueNames() -contains $Name) {
                $existed = $true
                $oldVal  = $key.GetValue($Name, $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
                $oldType = $key.GetValueKind($Name).ToString()
            }
        } catch { }
    }
    [void]$Script:Snapshot.Registry.Add([ordered]@{
        Path = $Path; Name = $Name; Existed = $existed; Value = $oldVal; Type = $oldType
    })
    Save-Snapshot
}

function Set-Reg {
    param(
        [string]$Path,
        [string]$Name,
        $Value,
        [ValidateSet("DWord", "String", "ExpandString", "QWord")]
        [string]$Type = "DWord"
    )
    if ($DryRun) {
        Write-Host "  [DRY-RUN][SET] $Path -> $Name ($Type) = $Value" -ForegroundColor DarkGray
        return
    }
    try {
        Record-RegBefore -Path $Path -Name $Name
        if (-not (Test-Path $Path)) { New-Item -Path $Path -Force | Out-Null }
        New-ItemProperty -Path $Path -Name $Name -Value $Value -PropertyType $Type -Force | Out-Null
        Write-Host "  [SET] $Path -> $Name = $Value" -ForegroundColor Green
    } catch {
        Write-Host "  [WARN] Reg failed $Path\$Name : $($_.Exception.Message)" -ForegroundColor Yellow
    }
}

function Remove-Reg {
    param([string]$Path, [string]$Name)
    if ($DryRun) {
        Write-Host "  [DRY-RUN][DEL] $Path -> $Name" -ForegroundColor DarkGray
        return
    }
    try {
        if (Test-Path $Path) {
            $item = Get-ItemProperty -Path $Path -Name $Name -ErrorAction SilentlyContinue
            if ($null -ne $item) {
                Remove-ItemProperty -Path $Path -Name $Name -Force -ErrorAction Stop
                Write-Host "  [DEL] $Path -> $Name" -ForegroundColor Cyan
            }
        }
    } catch {
        Write-Host "  [WARN] Del failed $Path\$Name : $($_.Exception.Message)" -ForegroundColor Yellow
    }
}

function Get-SvcStartType {
    param([string]$Name)
    $regPath = "HKLM:\SYSTEM\CurrentControlSet\Services\$Name"
    if (-not (Test-Path $regPath)) { return $null }
    try {
        switch ([int](Get-ItemProperty -Path $regPath -Name "Start" -ErrorAction Stop).Start) {
            0 { return "Boot" }
            1 { return "System" }
            2 { return "Automatic" }
            3 { return "Manual" }
            4 { return "Disabled" }
            default { return "Manual" }
        }
    } catch { return $null }
}

function Set-SvcSafe {
    param([string]$Name, [string]$TargetStartup, [bool]$StopIt = $false)
    if ($ProtectedServiceSet.Contains($Name) -and ($TargetStartup -eq "Disabled" -or $StopIt)) {
        Write-Host "  [BLOCKED] Protected service: $Name" -ForegroundColor Magenta
        return
    }
    $svc = Get-Service -Name $Name -ErrorAction SilentlyContinue
    if ($null -eq $svc) {
        Write-Host "  [SKIP] Service not present: $Name" -ForegroundColor DarkGray
        return
    }
    $beforeStart = Get-SvcStartType -Name $Name
    $wasRunning  = ($svc.Status -eq "Running")
    if ($DryRun) {
        Write-Host "  [DRY-RUN][SVC] $Name : $beforeStart -> $TargetStartup (stop=$StopIt)" -ForegroundColor DarkGray
        return
    }
    [void]$Script:Snapshot.Services.Add([ordered]@{
        Name = $Name; StartType = $beforeStart; WasRunning = $wasRunning
    })
    Save-Snapshot
    try {
        if ($StopIt -and $wasRunning) { Stop-Service -Name $Name -Force -ErrorAction SilentlyContinue }
        Set-Service -Name $Name -StartupType $TargetStartup -ErrorAction Stop
        if ($TargetStartup -eq "Automatic" -and -not $StopIt) {
            Start-Service -Name $Name -ErrorAction SilentlyContinue
        }
        Write-Host "  [SVC] $Name -> $TargetStartup" -ForegroundColor Green
    } catch {
        Write-Host "  [WARN] Service $Name error: $($_.Exception.Message)" -ForegroundColor Yellow
    }
}

function Set-TaskSafe {
    param([string]$TaskPath, [string]$TaskName, [bool]$Enable)
    $task = Get-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($null -eq $task) {
        Write-Host "  [SKIP] Task not found: $TaskPath$TaskName" -ForegroundColor DarkGray
        return
    }
    $wasEnabled = ($task.State -ne "Disabled")
    if ($DryRun) {
        $verb = if ($Enable) { "Enable" } else { "Disable" }
        Write-Host "  [DRY-RUN][TASK] $verb $TaskPath$TaskName" -ForegroundColor DarkGray
        return
    }
    [void]$Script:Snapshot.Tasks.Add([ordered]@{
        TaskPath = $TaskPath; TaskName = $TaskName; WasEnabled = $wasEnabled
    })
    Save-Snapshot
    try {
        if ($Enable) {
            Enable-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName | Out-Null
            Write-Host "  [TASK] Enabled: $TaskName" -ForegroundColor Cyan
        } else {
            Disable-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName | Out-Null
            Write-Host "  [TASK] Disabled: $TaskName" -ForegroundColor Green
        }
    } catch {
        Write-Host "  [WARN] Task $TaskName error: $($_.Exception.Message)" -ForegroundColor Yellow
    }
}

# ==============================================================================
# 4. Single Unified Optimization Profile (Win11 Pro + Dev + Gaming + Store-Safe)
# ==============================================================================
$UnifiedPolicies = @(
    # --- [A] Defender & SmartScreen Full Policy Disable (Tamper Protection must be OFF) ---
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender Security Center\Notifications'; Name = 'DisableNotifications';         Value = 1; Defender = $true }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender Security Center\Systray';       Name = 'HideSystray';                  Value = 1; Defender = $true }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\System';                                 Name = 'EnableSmartScreen';            Value = 0; Defender = $true }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender\Real-Time Protection';          Name = 'DisableRealtimeMonitoring';    Value = 1; Defender = $true }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender\Real-Time Protection';          Name = 'DisableBehaviorMonitoring';    Value = 1; Defender = $true }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender\Real-Time Protection';          Name = 'DisableIOAVProtection';        Value = 1; Defender = $true }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender\Spynet';                        Name = 'SpynetReporting';              Value = 0; Defender = $true }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender\Spynet';                        Name = 'SubmitSamplesConsent';         Value = 2; Defender = $true }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender\Reporting';                     Name = 'DisableGenericRePorts';        Value = 1; Defender = $true }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender\Reporting';                     Name = 'DisableEnhancedNotifications'; Value = 1; Defender = $true }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender\UX Configuration';              Name = 'Notification_Suppress';        Value = 1; Defender = $true }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender\Scan';                          Name = 'LowCpuPriority';               Value = 1; Defender = $true }

    # --- [B] Windows Search Cleanup (No Bing, No Web Search, No Highlights, No Cortana) ---
    @{ Path = 'HKCU:\SOFTWARE\Policies\Microsoft\Windows\Explorer';             Name = 'DisableSearchBoxSuggestions'; Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Windows Search';       Name = 'EnableDynamicContentInWSB';   Value = 0 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Windows Search';       Name = 'AllowCloudSearch';            Value = 0 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Windows Search';       Name = 'DisableWebSearch';            Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Windows Search';       Name = 'ConnectedSearchUseWeb';       Value = 0 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Windows Search';       Name = 'AllowCortana';                Value = 0 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\SearchSettings'; Name = 'IsDynamicSearchBoxEnabled';   Value = 0; RestoreValue = 1 }

    # --- [C] Windows 11 AI Bloat Removal (Win11Debloat 2026: Copilot, Recall, Click to Do, Paint/Notepad AI) ---
    @{ Path = 'HKCU:\SOFTWARE\Policies\Microsoft\Windows\WindowsCopilot'; Name = 'TurnOffWindowsCopilot'; Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsCopilot'; Name = 'TurnOffWindowsCopilot'; Value = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Policies\Microsoft\Windows\WindowsAI';      Name = 'DisableAIDataAnalysis'; Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsAI';      Name = 'DisableAIDataAnalysis'; Value = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Policies\Microsoft\Windows\WindowsAI';      Name = 'DisableClickToDo';      Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsAI';      Name = 'DisableClickToDo';      Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\WindowsNotepad';                   Name = 'DisableAIFeatures';     Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\Paint'; Name = 'DisableCocreator';      Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\Paint'; Name = 'DisableGenerativeFill'; Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\Paint'; Name = 'DisableImageCreator';   Value = 1 }

    # --- [D] Telemetry, Delivery Optimization (HTTP-only), Ads, Tips & Edge Debloat ---
    # DODownloadMode=0: HTTP only, no P2P upload, avoids deprecated 100 that breaks Microsoft Store
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization'; Name = 'DODownloadMode';                 Value = 0 }
    # Diagnostic Data: 1 = Required (lowest effective tier on Win11 Pro)
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DataCollection';       Name = 'AllowTelemetry';                 Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DataCollection';       Name = 'DoNotShowFeedbackNotifications'; Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\SQMClient\Windows';            Name = 'CEIPEnable';                     Value = 0 }
    # Consumer Features, Start/Lockscreen/Settings Ads & Tailored Experiences
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\CloudContent'; Name = 'DisableWindowsConsumerFeatures'; Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\CloudContent'; Name = 'DisableThirdPartySuggestions';   Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\CloudContent'; Name = 'DisableSoftLanding';             Value = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\AdvertisingInfo'; Name = 'Enabled';               Value = 0; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Privacy';         Name = 'TailoredExperiencesWithDiagnosticDataEnabled'; Value = 0; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Siuf\Rules';                             Name = 'NumberOfSIUFInPeriod';  Value = 0 }
    # Activity History upload off (WinUtil 26.10 style: keeps local Clipboard History intact)
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\System'; Name = 'PublishUserActivities'; Value = 0 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\System'; Name = 'UploadUserActivities';  Value = 0 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Clipboard';               Name = 'EnableClipboardHistory'; Value = 1; RestoreValue = 1 }
    # ContentDeliveryManager (ads, tips, suggested apps)
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager'; Name = 'SystemPaneSuggestionsEnabled';    Value = 0; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager'; Name = 'SoftLandingEnabled';              Value = 0; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager'; Name = 'SubscribedContent-338389Enabled'; Value = 0; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager'; Name = 'SubscribedContent-338388Enabled'; Value = 0; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager'; Name = 'SubscribedContent-338393Enabled'; Value = 0; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager'; Name = 'SubscribedContent-353694Enabled'; Value = 0; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager'; Name = 'SubscribedContent-353696Enabled'; Value = 0; RestoreValue = 1 }
    # Edge: Startup Boost, Background Mode, AI Sidebar, Shopping Assistant
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Edge'; Name = 'StartupBoostEnabled';          Value = 0 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Edge'; Name = 'BackgroundModeEnabled';        Value = 0 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Edge'; Name = 'HubsSidebarEnabled';           Value = 0 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Edge'; Name = 'EdgeShoppingAssistantEnabled'; Value = 0 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Edge'; Name = 'ShowRecommendationsEnabled';   Value = 0 }
    # Dev telemetry opt-out
    @{ Path = 'HKCU:\Environment'; Name = 'DOTNET_CLI_TELEMETRY_OPTOUT'; Value = '1'; Type = 'String' }

    # --- [E] Windows Update (WinUtil Recommended Pro Policy: Store-Safe, No Forced Driver Overwrite) ---
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU'; Name = 'NoAutoUpdate';                   Value = 0 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU'; Name = 'AUOptions';                      Value = 2 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate';    Name = 'ExcludeWUDriversInQualityUpdate'; Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate';    Name = 'DeferFeatureUpdates';            Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate';    Name = 'DeferFeatureUpdatesPeriodInDays'; Value = 365 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate';    Name = 'DeferQualityUpdates';            Value = 1 }
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate';    Name = 'DeferQualityUpdatesPeriodInDays'; Value = 4 }

    # --- [F] Win11 UI, Dev UX, Storage & Fast Startup ---
    # Disable Widgets
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Dsh'; Name = 'AllowNewsAndInterests'; Value = 0 }
    # Show File Extensions, Disable Start Recommendations, Enable Taskbar "End Task" (Dev favorite)
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced';                          Name = 'HideFileExt';               Value = 0; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced';                          Name = 'Start_IrisRecommendations'; Value = 0; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced';                          Name = 'Start_TrackProgs';          Value = 0; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced\TaskbarDeveloperSettings'; Name = 'TaskbarEndTask';            Value = 1; RestoreValue = 0 }
    # Disable Startup App Delay (Win11Debloat / haoyue-optimizer)
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Serialize'; Name = 'StartupDelayInMSec'; Value = 0 }
    # Disable Sticky Keys & Toggle Keys accidental popups
    @{ Path = 'HKCU:\Control Panel\Accessibility\StickyKeys'; Name = 'Flags'; Value = '506'; RestoreValue = '510'; Type = 'String' }
    @{ Path = 'HKCU:\Control Panel\Accessibility\ToggleKeys'; Name = 'Flags'; Value = '58';  RestoreValue = '62';  Type = 'String' }
    # Disable Fast Startup (verify via Shutdown -> Power On, not Restart)
    @{ Path = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power'; Name = 'HiberbootEnabled'; Value = 0; RestoreValue = 1 }
    # Safe NTFS I/O trim (disable 8.3 short names + disable last-access timestamp writes)
    @{ Path = 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem'; Name = 'NtfsDisable8dot3NameCreation'; Value = 1; RestoreValue = 2 }
    @{ Path = 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem'; Name = 'NtfsDisableLastAccessUpdate';  Value = -2147483645; RestoreValue = -2147483646 }

    # --- [G] Gaming & Low-Latency (Valorant / OBS / High-Polling Mouse Safe) ---
    # Disable Game DVR background capture while keeping Game Mode ON
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\GameDVR';       Name = 'AllowGameDVR';        Value = 0 }
    @{ Path = 'HKCU:\System\GameConfigStore';                            Name = 'GameDVR_Enabled';     Value = 0; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\GameDVR'; Name = 'AppCaptureEnabled';   Value = 0; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\GameBar';                        Name = 'AllowAutoGameMode';   Value = 1; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\GameBar';                        Name = 'AutoGameModeEnabled'; Value = 1; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\GameBar';                        Name = 'ShowStartupPanel';    Value = 0; RestoreValue = 1 }
    @{ Path = 'HKCU:\SOFTWARE\Microsoft\GameBar';                        Name = 'ShowGameBarTips';     Value = 0; RestoreValue = 1 }
    # FIXED "Windows NT" MMCSS low-latency game & network scheduling
    @{ Path = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile';             Name = 'NetworkThrottlingIndex'; Value = -1;     RestoreValue = 10 }
    @{ Path = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile';             Name = 'SystemResponsiveness';   Value = 10;     RestoreValue = 20 }
    @{ Path = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games'; Name = 'GPU Priority';           Value = 8;      RestoreValue = 8 }
    @{ Path = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games'; Name = 'Priority';               Value = 6;      RestoreValue = 2 }
    @{ Path = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games'; Name = 'Scheduling Category';    Value = 'High'; RestoreValue = 'Medium'; Type = 'String' }
    @{ Path = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games'; Name = 'SFIO Priority';          Value = 'High'; RestoreValue = 'Normal'; Type = 'String' }
    # Disable Mouse Acceleration (does NOT shrink MouseDataQueueSize -> safe for 1000Hz-8000Hz mice)
    @{ Path = 'HKCU:\Control Panel\Mouse'; Name = 'MouseSpeed';      Value = '0'; RestoreValue = '1';  Type = 'String' }
    @{ Path = 'HKCU:\Control Panel\Mouse'; Name = 'MouseThreshold1'; Value = '0'; RestoreValue = '6';  Type = 'String' }
    @{ Path = 'HKCU:\Control Panel\Mouse'; Name = 'MouseThreshold2'; Value = '0'; RestoreValue = '10'; Type = 'String' }
    # Disable LLMNR broadcast noise (keeps Tailscale / DNS / LAN intact)
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\DNSClient'; Name = 'EnableMulticast'; Value = 0 }
)

# Services to disable (strictly vetted: zero impact on Store, Vanguard, Tailscale, Bluetooth, Print-to-PDF, IME)
$ServicesToDisable = @(
    @{ Name = "DiagTrack";      Default = "Automatic" }  # Connected User Experiences & Telemetry
    @{ Name = "WerSvc";         Default = "Manual"    }  # Windows Error Reporting
    @{ Name = "MapsBroker";     Default = "Manual"    }  # Downloaded Maps Manager
    @{ Name = "RetailDemo";     Default = "Manual"    }  # Retail Demo Service
    @{ Name = "Fax";            Default = "Manual"    }  # Fax Service
    @{ Name = "RemoteRegistry"; Default = "Disabled"  }  # Remote Registry
    @{ Name = "WSAIFabricSvc";  Default = "Manual"    }  # Windows AI Fabric Service (Win11 24H2+)
    @{ Name = "SysMain";        Default = "Automatic" }  # Superfetch / SysMain
)

# Telemetry Scheduled Tasks to disable
$TasksToDisable = @(
    @{ Path = "\Microsoft\Windows\Application Experience\";                        Name = "Microsoft Compatibility Appraiser" }
    @{ Path = "\Microsoft\Windows\Customer Experience Improvement Program\";       Name = "Consolidator" }
    @{ Path = "\Microsoft\Windows\Customer Experience Improvement Program\";       Name = "UsbCeip" }
    @{ Path = "\Microsoft\Windows\Windows Error Reporting\";                       Name = "QueueReporting" }
)

# Safe UWP Bloatware (strictly excludes Store, VCLibs, UI.Xaml, DesktopAppInstaller, Winget, Xbox/GamingServices)
$SafeBloatApps = @(
    "Microsoft.BingNews"
    "Microsoft.BingWeather"
    "Microsoft.MicrosoftSolitaireCollection"
    "Clipchamp.Clipchamp"
    "Microsoft.WindowsFeedbackHub"
    "Microsoft.GetHelp"
    "Microsoft.Getstarted"
    "Microsoft.Todos"
    "Microsoft.PowerAutomateDesktop"
    "MicrosoftCorporationII.QuickAssist"
)

# ==============================================================================
# 5. Mode A: -RepairStore
# ==============================================================================
if ($RepairStore) {
    Write-Host "==========================================================" -ForegroundColor Cyan
    Write-Host " Win11-Optimize-Pro v$($Script:ToolVersion) - REPAIR MICROSOFT STORE"       -ForegroundColor Cyan
    Write-Host "==========================================================" -ForegroundColor Cyan

    $repaired = 0
    foreach ($kv in $ProtectedServiceDefaults.GetEnumerator()) {
        $cur = Get-SvcStartType -Name $kv.Key
        if ($null -eq $cur) { continue }
        if ($cur -eq "Disabled") {
            Write-Host "  [FIX SVC] $($kv.Key) : Disabled -> $($kv.Value)" -ForegroundColor Yellow
            if (-not $DryRun) {
                try {
                    if ($kv.Value -in @("Boot", "System")) {
                        & sc.exe config $kv.Key start= $kv.Value.ToLower() | Out-Null
                        if ($LASTEXITCODE -ne 0) { throw "sc.exe config failed for $($kv.Key) (exit $LASTEXITCODE)" }
                    } else {
                        Set-Service -Name $kv.Key -StartupType $kv.Value -ErrorAction Stop
                    }
                    if ($kv.Value -eq "Automatic") { Start-Service -Name $kv.Key -ErrorAction SilentlyContinue }
                    $repaired++
                } catch {
                    Write-Host "  [WARN] Failed to repair $($kv.Key): $($_.Exception.Message)" -ForegroundColor Red
                }
            } else { $repaired++ }
        }
    }

    $doPath = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization'
    if (Test-Path $doPath) {
        $doKey = Get-Item -Path $doPath -ErrorAction SilentlyContinue
        $doVal = $null
        if ($null -ne $doKey -and ($doKey.GetValueNames() -contains 'DODownloadMode')) {
            $doVal = $doKey.GetValue('DODownloadMode')
        }
        if ($null -ne $doVal -and [int]$doVal -eq 100) {
            Write-Host "  [FIX REG] DODownloadMode 100 -> 0 (Store-safe HTTP only)" -ForegroundColor Yellow
            Set-Reg -Path $doPath -Name 'DODownloadMode' -Value 0 -Type 'DWord'
            $repaired++
        }
    }

    if ($repaired -eq 0) {
        Write-Host "`n[OK] All Store-safe services & Delivery Optimization settings are healthy." -ForegroundColor Green
    } else {
        Write-Host "`n[DONE] Repaired $repaired item(s). Please reboot." -ForegroundColor Cyan
    }
    exit 0
}

# ==============================================================================
# 6. Mode B: -Restore
# ==============================================================================
if ($Restore) {
    Write-Host "==========================================================" -ForegroundColor Cyan
    Write-Host " Win11-Optimize-Pro v$($Script:ToolVersion) - RESTORE / ROLLBACK"           -ForegroundColor Cyan
    Write-Host "==========================================================" -ForegroundColor Cyan

    $snapPath = Get-LatestSnapshotPath
    if ($null -ne $snapPath) {
        Write-Host "[Step] Restoring exact pre-change state from: $snapPath" -ForegroundColor White
        $snap = Get-Content -Path $snapPath -Raw -Encoding UTF8 | ConvertFrom-Json

        if ($null -ne $snap.Registry) {
            $regs = @($snap.Registry)
            [array]::Reverse($regs)
            foreach ($r in $regs) {
                if ($DryRun) {
                    $act = if ($r.Existed) { "SET $($r.Value)" } else { "DEL" }
                    Write-Host "  [DRY-RUN][RESTORE REG] $($r.Path) -> $($r.Name) : $act" -ForegroundColor DarkGray
                    continue
                }
                try {
                    if ($r.Existed) {
                        if (-not (Test-Path $r.Path)) { New-Item -Path $r.Path -Force | Out-Null }
                        $t = if ($r.Type) { $r.Type } else { "DWord" }
                        New-ItemProperty -Path $r.Path -Name $r.Name -Value $r.Value -PropertyType $t -Force | Out-Null
                        Write-Host "  [RESTORE REG] $($r.Path) -> $($r.Name) = $($r.Value)" -ForegroundColor Cyan
                    } else {
                        Remove-Reg -Path $r.Path -Name $r.Name
                    }
                } catch {
                    Write-Host "  [WARN] Restore reg failed $($r.Path)\$($r.Name): $($_.Exception.Message)" -ForegroundColor Yellow
                }
            }
        }

        if ($null -ne $snap.Services) {
            foreach ($s in @($snap.Services)) {
                if ($DryRun) {
                    Write-Host "  [DRY-RUN][RESTORE SVC] $($s.Name) -> $($s.StartType)" -ForegroundColor DarkGray
                    continue
                }
                try {
                    if ($s.StartType) {
                        Set-Service -Name $s.Name -StartupType $s.StartType -ErrorAction Stop
                        if ($s.WasRunning) { Start-Service -Name $s.Name -ErrorAction SilentlyContinue }
                        Write-Host "  [RESTORE SVC] $($s.Name) -> $($s.StartType)" -ForegroundColor Cyan
                    }
                } catch {
                    Write-Host "  [WARN] Restore svc failed $($s.Name): $($_.Exception.Message)" -ForegroundColor Yellow
                }
            }
        }

        if ($null -ne $snap.Tasks) {
            foreach ($t in @($snap.Tasks)) {
                if ($t.WasEnabled) {
                    Set-TaskSafe -TaskPath $t.TaskPath -TaskName $t.TaskName -Enable $true
                }
            }
        }

        Write-Host "`n[DONE] Snapshot rollback finished. Please reboot." -ForegroundColor Cyan
        exit 0
    }

    Write-Host "[WARN] No backup snapshot found. Falling back to default restore..." -ForegroundColor Yellow
    foreach ($entry in $UnifiedPolicies) {
        $t = if ($entry.ContainsKey('Type')) { $entry.Type } else { "DWord" }
        if ($entry.ContainsKey('RestoreValue')) {
            Set-Reg -Path $entry.Path -Name $entry.Name -Value $entry.RestoreValue -Type $t
        } else {
            Remove-Reg -Path $entry.Path -Name $entry.Name
        }
    }
    foreach ($s in $ServicesToDisable) {
        Set-SvcSafe -Name $s.Name -TargetStartup $s.Default -StopIt $false
    }
    foreach ($t in $TasksToDisable) {
        Set-TaskSafe -TaskPath $t.Path -TaskName $t.Name -Enable $true
    }
    Write-Host "`n[DONE] Default restore finished. Please reboot." -ForegroundColor Cyan
    exit 0
}

# ==============================================================================
# 7. Mode C: APPLY UNIFIED PROFILE
# ==============================================================================
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " Win11-Optimize-Pro v$($Script:ToolVersion) (Unified Profile)"              -ForegroundColor Cyan
Write-Host " OS: $($OS.Edition) (Build $($OS.Build)) | DryRun: $DryRun" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

if ($KeepDefender) {
    Write-Host "[KEEP DEFENDER] Defender / SmartScreen policy entries will be skipped." -ForegroundColor Yellow
}

if (-not $DryRun) {
    if (-not (Test-Path $BackupDir)) {
        New-Item -Path $BackupDir -ItemType Directory -Force | Out-Null
    }
    $Script:SnapshotPath = Join-Path $BackupDir ("backup_" + (Get-Date -Format 'yyyyMMdd_HHmmssfff') + ".json")
    Save-Snapshot -Announce
}

if ($OS.IsHome) {
    Write-Host "[WARN] Windows Home detected: Pro-only Group Policy keys (WU, Telemetry=1, Defender) may be ignored." -ForegroundColor Yellow
}

# Pre-check Tamper Protection before Defender disable policies
if (-not $KeepDefender) {
    Write-Host "`n[Pre-Check] Checking Windows Defender Tamper Protection..." -ForegroundColor White
    try {
        $mp = Get-MpComputerStatus -ErrorAction Stop
        if ($mp.IsTamperProtected) {
            Write-Host "  [ALERT] Tamper Protection is ON! Turn it OFF in Windows Security -> Virus & threat protection -> Manage settings first, or Defender policies will be blocked/reverted." -ForegroundColor Red
        } else {
            Write-Host "  [OK] Tamper Protection is OFF." -ForegroundColor Green
        }
    } catch {
        Write-Host "  [INFO] Defender status unavailable (may already be disabled or replaced by 3rd-party AV)." -ForegroundColor DarkGray
    }
}

# Create System Restore Point
if (-not $DryRun) {
    Write-Host "`n[Step 1] Creating System Restore Point..." -ForegroundColor White
    try {
        Checkpoint-Computer -Description "Before_Win11_Optimize_Pro_v$($Script:ToolVersion)" -RestorePointType "MODIFY_SETTINGS" -ErrorAction Stop
        Write-Host "  [OK] Restore point created." -ForegroundColor Green
    } catch {
        Write-Host "  [WARN] Skipped restore point (System Protection off or 24h cooldown): $($_.Exception.Message)" -ForegroundColor Yellow
    }
}

try {
# Apply Registry Policies
Write-Host "`n[Step 2] Applying Unified Registry Policies (Defender / Search / AI / Telemetry / WU / UI / Gaming)..." -ForegroundColor White
foreach ($entry in $UnifiedPolicies) {
    if ($KeepDefender -and $entry.ContainsKey('Defender')) {
        Write-Host "  [KEEP] Defender policy skipped: $($entry.Name)" -ForegroundColor DarkGray
        continue
    }
    $t = if ($entry.ContainsKey('Type')) { $entry.Type } else { "DWord" }
    Set-Reg -Path $entry.Path -Name $entry.Name -Value $entry.Value -Type $t
}

# Disable Vetted Telemetry & Idle Services
Write-Host "`n[Step 3] Disabling Vetted Telemetry & Idle Services (Store/Vanguard/Tailscale Hard-Protected)..." -ForegroundColor White
foreach ($s in $ServicesToDisable) {
    Set-SvcSafe -Name $s.Name -TargetStartup "Disabled" -StopIt $true
}

# Disable Telemetry Scheduled Tasks
Write-Host "`n[Step 4] Disabling Telemetry Scheduled Tasks..." -ForegroundColor White
foreach ($t in $TasksToDisable) {
    Set-TaskSafe -TaskPath $t.Path -TaskName $t.Name -Enable $false
}

# Safe UWP Bloatware Removal (Store/Xbox/Winget Protected)
Write-Host "`n[Step 5] Removing Safe UWP Bloatware (Store / Xbox / Winget Protected)..." -ForegroundColor White
foreach ($pkgName in $SafeBloatApps) {
    $pkgs = Get-AppxPackage -Name $pkgName -AllUsers -ErrorAction SilentlyContinue
    if ($null -eq $pkgs) { continue }
    foreach ($pkg in $pkgs) {
        if ($DryRun) {
            Write-Host "  [DRY-RUN][REMOVE APPX] $($pkg.Name)" -ForegroundColor DarkGray
        } else {
            try {
                Remove-AppxPackage -Package $pkg.PackageFullName -AllUsers -ErrorAction Stop
                Write-Host "  [REMOVED APPX] $($pkg.Name)" -ForegroundColor Green
            } catch {
                Write-Host "  [WARN] Could not remove $($pkg.Name): $($_.Exception.Message)" -ForegroundColor Yellow
            }
        }
    }
}
} finally {
    Save-Snapshot -Announce
}

Write-Host "`n[DONE] Win11-Optimize-Pro v$($Script:ToolVersion) completed." -ForegroundColor Cyan
Write-Host "  1. REBOOT your PC for all registry/service changes to take effect." -ForegroundColor White
Write-Host "  2. In Win11 24H2+, if MsMpEng.exe still restarts, install a lightweight AV (e.g. Huorong) to take over." -ForegroundColor White
Write-Host "  3. To verify Fast Startup is off, test via SHUTDOWN -> POWER ON (not Restart)." -ForegroundColor White
Write-Host "  4. Rollback anytime:   powershell -ExecutionPolicy Bypass -File .\Win11-Optimize-Pro.ps1 -Restore" -ForegroundColor White
Write-Host "  5. Repair MS Store:    powershell -ExecutionPolicy Bypass -File .\Win11-Optimize-Pro.ps1 -RepairStore" -ForegroundColor White
