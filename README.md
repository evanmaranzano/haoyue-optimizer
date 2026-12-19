# 皓月定制优化工具 v4.0.1 (Unified Edition)

Windows 11 专业版深度优化 CLI + 独立 PowerShell 脚本，**单一统一配置**（不再拆分 `safe` / `aggressive` 档位），融合 Chris Titus WinUtil（26.11）与 Win11Debloat（2026）最佳实践，支持：

- `scan → plan → apply → verify → rollback → report`
- **单一统一配置 (`default`)**：针对 Win11 专业版 + 全关 Defender + 开发 /《无畏契约》/ Tailscale / OBS 场景
- **强保护硬白名单**：绝对不禁用微软商店（`AppXSvc`/`ClipSVC`/`InstallService`/`TokenBroker`/`wuauserv`/`BITS`/`DoSvc` 等）、Vanguard（`vgc`/`vgk`）、Tailscale/VPN（`BFE`/`MpsSvc`/`RasMan`）、蓝牙耳机（`BthHFSrv`）、无线电管理（`RmSvc`）、Print-to-PDF（`Spooler`）、输入法与剪贴板（`TabletInputService`）
- **一键修复商店服务**：`repair-store-safe`（CLI 与交互菜单均内置）
- **动作级自动备份与一键回滚**：`rollback latest`
- **附带零依赖单文件 PowerShell 版**：`scripts/Win11-Optimize-Pro.ps1`

## v4.0 核心修复与开源融合

- 修复 `gaming.py` / `network.py` 中 MMCSS 注册表路径漏写 `NT` 导致的无效写入
- 移除误禁 `XblAuthManager` / `RmSvc` / `BthHFSrv` / `RasMan` / `TabletInputService` 的服务隐患
- 移除 `AutoRestartShell=0`、`lsass.exe` 低优先级 IFEO、`OverlayTestMode=0`、`fsutil 8dot3name set 0`、`MouseDataQueueSize=16`、`Disk\TimeOutValue=0`、`useplatformtick` 等高危或反向 Bug
- 融合 **Win11Debloat 2026**：关闭 Copilot、Recall、Click to Do、`WSAIFabricSvc`、画图/记事本 AI、Edge AI 侧边栏与购物助手、任务栏“结束任务”、取消启动延迟、安全精简预装 UWP
- 融合 **Chris Titus WinUtil 26.11**：Win11 专业版更新策略（仅通知下载 + 禁止自动覆盖驱动 + 功能更新延迟 365 天 + 质量补丁延迟 4 天）、关闭活动历史云上传但保留本地剪贴板历史（`Win + V`）

## 快速运行

```powershell
# 只读体检与生成计划
python -m haoyue_optimizer.main doctor
python -m haoyue_optimizer.main scan
python -m haoyue_optimizer.main plan --out plan.json

# 应用计划（管理员 PowerShell，运行前请先在安全中心关闭“篡改保护”）
python -m haoyue_optimizer.main apply --plan plan.json --yes
python -m haoyue_optimizer.main rollback latest

# 一键修复被旧工具禁用的微软商店受保护服务
python -m haoyue_optimizer.main repair-store-safe

# 或直接运行附带的独立 PowerShell 脚本
powershell -ExecutionPolicy Bypass -File .\scripts\Win11-Optimize-Pro.ps1 -DryRun
powershell -ExecutionPolicy Bypass -File .\scripts\Win11-Optimize-Pro.ps1
```

## 测试

```powershell
python -m unittest discover -s tests -v
```

CI（`.github/workflows/windows-behavior-regression.yml`，PR 与 master push 触发）只运行已审计的安全性测试子集（仅 mock 与临时目录，不执行真实 sc/注册表/服务写操作），与本地使用同一命令：

```powershell
# 最小回归（回滚错误上报 + sc start/stop 失败）
python -m unittest -v tests.test_rollback_errors tests.test_service_rollback_errors

# 完整安全子集
python -m unittest -v tests.test_rollback_errors tests.test_service_rollback_errors tests.test_service_state tests.test_service_state_snapshot tests.test_subprocess_rollback tests.test_docs_version_contract tests.test_backup_report tests.test_atomic_backup
```
