from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from haoyue_optimizer import DEFAULT_PRESET, PRESETS
from haoyue_optimizer.core.admin import is_admin
from haoyue_optimizer.core.backup import backup_root, read_backup
from haoyue_optimizer.core.executor import apply_plan, rollback_backup
from haoyue_optimizer.core.planner import build_plan, build_store_safe_repair_plan
from haoyue_optimizer.core.report import export_report
from haoyue_optimizer.core.validation import PlanValidationError, validate_plan_for_apply
from haoyue_optimizer.ui.format import BOLD, CYAN, DIM, GREEN, RED, RESET, YELLOW, banner, clear_screen, pause, risk_label, section
from haoyue_optimizer.ui.scan import summarize_plan_status
from haoyue_optimizer.ui.selection import parse_selection


def run_interactive() -> int:
    clear_screen()
    print(banner())
    if not is_admin():
        print(f"  {RED}请以管理员身份运行此工具！{RESET}")
        print("  右键点击 → 以管理员身份运行")
        pause()
        return 1
    while True:
        print_main_menu()
        choice = input(f"  选择 [{GREEN}1-8{RESET}, {DIM}0{RESET}]: ").strip()
        if choice == "0":
            print(f"\n  {DIM}退出。{RESET}")
            return 0
        if choice == "1":
            scan_and_supplement()
        elif choice == "2":
            apply_unified()
        elif choice == "3":
            custom_select()
        elif choice == "4":
            generate_plan()
        elif choice == "5":
            show_items()
        elif choice == "6":
            repair_store_menu()
        elif choice == "7":
            rollback_menu()
        elif choice == "8":
            print(section("系统体检"))
            print_doctor()
        else:
            print(f"  {DIM}无效选项{RESET}")
        pause()


def print_main_menu() -> None:
    print(section("主菜单 [管理员 | 单一统一配置]"))
    print(f"    {GREEN}1{RESET}  扫描系统 + 智能补充缺失项")
    print(f"    {GREEN}2{RESET}  一键应用统一优化方案")
    print(f"    {CYAN}3{RESET}  自定义勾选优化项")
    print(f"    {CYAN}4{RESET}  生成 / 查看 JSON 计划")
    print(f"    {CYAN}5{RESET}  查看全部优化项")
    print(f"    {YELLOW}6{RESET}  一键修复微软商店受保护服务 (repair-store-safe)")
    print(f"    {RED}7{RESET}  恢复备份 (rollback)")
    print(f"    {DIM}8{RESET}  系统体检 (doctor)")
    print(f"    {DIM}0{RESET}  退出")
    print()


def print_scan_summary(preset: str, summary: dict) -> None:
    print(section(f"扫描结果: {preset}"))
    print(f"  {GREEN}已生效: {len(summary['applied'])}{RESET}")
    for item in summary["applied"][:20]:
        print(f"    {GREEN}✓{RESET} {item['title']}")
    print(f"\n  {YELLOW}缺失: {len(summary['missing'])}{RESET}")
    for item in summary["missing"][:30]:
        print(f"    {YELLOW}✗{RESET} {item['title']}")
    print(f"\n  {DIM}提示项: {len(summary['advisory'])}{RESET}")
    for item in summary["advisory"][:20]:
        print(f"    {DIM}! {item['title']}{RESET}")


def print_items(items: list[dict]) -> None:
    by_cat: dict[str, list[tuple[int, dict]]] = {}
    for i, item in enumerate(items):
        by_cat.setdefault(item.get("category", "other"), []).append((i, item))
    for cat, entries in by_cat.items():
        print(f"\n  {BOLD}[{cat}]{RESET}")
        for i, item in entries:
            print(f"    {DIM}{i + 1:3d}{RESET}  {risk_label(item['risk'])}  {item['title']}")


def scan_and_supplement() -> None:
    clear_screen()
    print(banner())
    plan = build_plan(DEFAULT_PRESET)
    summary = summarize_plan_status(plan)
    print_scan_summary(DEFAULT_PRESET, summary)
    if not summary["missing"]:
        print(f"\n  {GREEN}所有优化项均已生效，无需补充。{RESET}")
        return
    confirm = input(f"\n  是否补充缺失项？[{GREEN}y{RESET}/{DIM}N{RESET}]: ").strip().lower()
    if confirm != "y":
        print(f"  {YELLOW}已取消{RESET}")
        return
    missing_plan = {**plan, "items": summary["missing"]}
    execute_plan(missing_plan)


def apply_unified() -> None:
    clear_screen()
    print(banner())
    plan = build_plan(DEFAULT_PRESET)
    summary = summarize_plan_status(plan)
    print_scan_summary(DEFAULT_PRESET, summary)
    if not plan["items"]:
        print(f"\n  {GREEN}无优化项。{RESET}")
        return
    execute_plan(plan)


def custom_select() -> None:
    clear_screen()
    print(banner())
    plan = build_plan(DEFAULT_PRESET)
    print(section("自定义勾选优化项"))
    print_items(plan["items"])
    raw = input(f"\n  输入编号（如 1,3,5），{GREEN}all{RESET} 全选，{GREEN}safe{RESET} 只选 green: ").strip()
    indices = parse_selection(raw, len(plan["items"]), plan["items"])
    if not indices:
        print(f"  {YELLOW}没有选中任何优化项{RESET}")
        return
    selected_items = [plan["items"][i] for i in indices]
    selected_plan = {**plan, "items": selected_items}
    execute_plan(selected_plan)


def generate_plan() -> None:
    clear_screen()
    print(banner())
    out = plan_output_path(DEFAULT_PRESET)
    plan = build_plan(DEFAULT_PRESET)
    text = json.dumps(plan, ensure_ascii=False, indent=2)
    out.write_text(text, encoding="utf-8")
    print(f"\n  {GREEN}计划已保存: {out}{RESET}")
    print(f"    优化项: {len(plan['items'])}")


def show_items() -> None:
    clear_screen()
    print(banner())
    plan = build_plan(DEFAULT_PRESET)
    print(f"\n  {BOLD}全部优化项 ({len(plan['items'])} 项){RESET}")
    print_items(plan["items"])


def repair_store_menu() -> None:
    clear_screen()
    print(banner())
    plan, actions = build_store_safe_repair_plan()
    if not plan["items"]:
        print(f"\n  {GREEN}所有微软商店与受保护服务状态正常，无需修复。{RESET}")
        return
    print(section(f"发现 {len(plan['items'])} 个被禁用的受保护服务"))
    for item in plan["items"]:
        print(f"    {YELLOW}• {item['title']}{RESET}")
    confirm = input(f"\n  输入 {RED}REPAIR{RESET} 确认一键恢复: ").strip()
    if confirm != "REPAIR":
        print(f"  {YELLOW}已取消{RESET}")
        return
    backup = apply_plan(plan, additional_actions=actions)
    print(f"\n  {GREEN}修复完成！备份: {backup.get('backup_path', '内存')}{RESET}")


def rollback_menu() -> None:
    clear_screen()
    print(banner())
    root = backup_root()
    if not root.exists():
        print(f"  {DIM}无备份文件{RESET}")
        return
    backups = sorted(root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not backups:
        print(f"  {DIM}无备份文件{RESET}")
        return
    print(f"  {BOLD}可用备份 ({len(backups)} 个):{RESET}")
    for i, f in enumerate(backups[:10]):
        size_kb = f.stat().st_size / 1024
        mtime = datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        print(f"    {DIM}{i + 1}{RESET}  {f.name}  ({size_kb:.1f} KB, {mtime})")
    sel = input(f"\n  选择编号恢复 (回车取消): ").strip()
    if not sel.isdigit() or int(sel) < 1 or int(sel) > min(len(backups), 10):
        print(f"  {YELLOW}已取消{RESET}")
        return
    path = backups[int(sel) - 1]
    backup = read_backup(path)
    result = rollback_backup(backup)
    errors = result.get("errors") or []
    if errors:
        print(f"\n  {RED}回滚完成但存在 {len(errors)} 个错误:{RESET}")
        for error in errors:
            print(
                f"    {error.get('target', 'unknown')} "
                f"({error.get('action_id', 'unknown')}): {error.get('error', 'unknown error')}"
            )
        return
    print(f"\n  {GREEN}已回滚: {path.name}{RESET}")


def print_doctor() -> None:
    for preset in PRESETS:
        plan = build_plan(preset)
        item_count = len(plan["items"])
        action_count = sum(len(item["actions"]) for item in plan["items"])
        print(f"    {CYAN}{preset:14s}{RESET}  {item_count} 项 / {action_count} 动作")


def execute_plan(plan: dict) -> None:
    try:
        summary = validate_plan_for_apply(plan)
    except PlanValidationError as exc:
        print(f"\n  {RED}计划校验失败: {exc}{RESET}")
        return

    print_risk_summary(plan, summary)
    confirm = input(f"\n  输入 {RED}APPLY{RESET} 确认执行: ").strip()
    if confirm != "APPLY":
        print(f"  {YELLOW}已取消{RESET}")
        return

    print(f"\n  {BOLD}执行中...{RESET}\n")
    start = time.time()

    def on_progress(title: str, status: str, action_statuses: list[str]) -> None:
        passed = sum(1 for s in action_statuses if s == "passed")
        skipped = sum(1 for s in action_statuses if s in ("skipped", "unsupported"))
        failed = sum(1 for s in action_statuses if s not in ("passed", "skipped", "unsupported"))
        parts = []
        if passed:
            parts.append(f"{GREEN}{passed}✓{RESET}")
        if skipped:
            parts.append(f"{DIM}{skipped}⊘{RESET}")
        if failed:
            parts.append(f"{RED}{failed}✗{RESET}")
        icon = f"{GREEN}✓{RESET}" if not failed and not skipped else (f"{YELLOW}⊘{RESET}" if not failed else f"{RED}✗{RESET}")
        print(f"    {icon} {title}  ({', '.join(parts)})")

    backup = apply_plan(plan, on_progress=on_progress)
    elapsed = time.time() - start
    report_path = export_report(plan, backup)
    print_execution_result(backup, report_path, elapsed)


def print_risk_summary(plan: dict, summary: dict) -> None:
    print(section("即将应用计划"))
    print(f"    优化项: {summary['item_count']}")
    print(f"    动作数: {summary['action_count']}")

    if summary["requires_reboot"]:
        print(f"    {YELLOW}需要重启的项: {summary['requires_reboot']}{RESET}")

    for item in plan["items"]:
        print(f"    {risk_label(item['risk'])}  {item['title']}")


def print_execution_result(backup: dict, report_path: Path, elapsed: float) -> None:
    ok = fail = skip = 0
    skipped_details: list[str] = []
    for item in backup.get("items", []):
        for act in item.get("actions", []):
            status = act.get("verify", {}).get("status", "failed")
            if status == "passed":
                ok += 1
            elif status in ("skipped", "unsupported"):
                skip += 1
                skipped_details.append(f"{item.get('title', '?')} → {act.get('action_id', '?')}")
            else:
                fail += 1
    print(f"\n  {BOLD}执行完成{RESET} ({elapsed:.1f}s)")
    print(f"  {'─' * 48}")
    print(f"    {GREEN}✓ 成功: {ok}{RESET}")
    if skip:
        print(f"    {DIM}⊘ 跳过: {skip}{RESET}")
        for detail in skipped_details:
            print(f"      {DIM}• {detail}{RESET}")
    if fail:
        print(f"    {RED}✗ 失败: {fail}{RESET}")
    print(f"\n    {DIM}报告: {report_path}{RESET}")
    print(f"    {DIM}备份: {backup.get('backup_path', '内存')}{RESET}")
    if fail:
        print(f"\n    {YELLOW}部分项失败，可使用菜单 7 回滚{RESET}")


def plan_output_path(preset: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return Path.cwd() / f"{preset}-plan-{stamp}.json"
