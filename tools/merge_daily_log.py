#!/usr/bin/env python3
# merge_daily_log.py — 把当日各 agent 分文件机械拼接成合订本（派生只读物生成器）
# 用法：
#   python tools/merge_daily_log.py                # 默认处理「昨天＋今天」，跨零点收口
#   python tools/merge_daily_log.py --date 2026-11-27
#   python tools/merge_daily_log.py --dry-run      # 只预览不写入不提交
# 行为：pull 校验 -> 读分文件 -> 生成合订本（幂等：无变化跳过）-> commit -> push
# 保护：
#   1. 某日期无分文件 -> 跳过，绝不覆盖既有文件
#   2. 目标已存在但页眉不是脚本标记 -> 不覆盖，报告人工处理
# 依赖：Python 3.8+（标准库，启动时运行时校验）、git（启动时探测）
# 2026-11-29 OPT-04（lantai-ops 拍板落地）：军规 5 依赖探测补齐（同 log_append.py 口径）

import argparse
import datetime
import shutil
import subprocess
import sys
from pathlib import Path
# 兼容 Python 3.8：全部函数注解省略（3.10 的 dict|None 语法不可用）

MARKER = "派生只读物"
MIN_PY = (3, 8)

GIT_HELP = (
    "[失败] 未检测到 git，本命令无法继续。请先安装 git：\n"
    "       下载页：https://git-scm.com/downloads\n"
    "       Windows：winget install --id Git.Git -e；macOS：brew install git；\n"
    "       Ubuntu/Debian：sudo apt install git。装好后重开终端再重试。"
)


def check_python(version=None) -> None:
    v = tuple(version if version is not None else sys.version_info)[:3]
    if v < MIN_PY:
        print("[失败] 需要 Python %d.%d+，当前 %d.%d.%d。请升级后重试：https://www.python.org/downloads/"
              % (MIN_PY[0], MIN_PY[1], v[0], v[1], v[2]))
        sys.exit(1)


def ensure_git() -> None:
    if shutil.which("git") is None:
        print(GIT_HELP)
        sys.exit(1)


def run_git(args: list, cwd: Path) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git"] + args, cwd=str(cwd), capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        print(GIT_HELP)
        sys.exit(1)


def has_remote(repo: Path) -> bool:
    r = run_git(["remote"], repo)
    return r.returncode == 0 and bool(r.stdout.strip())


def pull_sync(repo: Path) -> bool:
    if not has_remote(repo):
        return True
    if run_git(["pull", "--ff-only"], repo).returncode == 0:
        return True
    if run_git(["pull", "--rebase"], repo).returncode == 0:
        return True
    run_git(["rebase", "--abort"], repo)
    return False


def build_merge(dlog: Path, d: str):
    """读 daily-log/<d>.<agent>.md 分文件，返回 {content, count, parts}；无分文件返回 None。"""
    parts = sorted(dlog.glob(f"{d}.*.md"), key=lambda p: p.name)
    parts = [p for p in parts if p.name != f"{d}.md"]
    if not parts:
        return None
    out = [f"# 每日流水合订件 · {d}", "",
           f"> {MARKER}：由 tools/merge_daily_log.py 机械生成；权威源为当日各分文件（{d}.<agent>.md）；禁止手工编辑本文件。",
           ""]
    total = 0
    for p in parts:
        agent = p.name[len(d) + 1:-3]
        out += [f"## {agent}", ""]
        lines = p.read_text(encoding="utf-8").splitlines()
        i = 0
        while i < len(lines) and (not lines[i].strip() or lines[i].startswith("#") or lines[i].startswith(">")):
            i += 1
        while i < len(lines):
            out.append(lines[i])
            if lines[i].strip():
                total += 1
            i += 1
        out.append("")
    return {"content": "\n".join(out) + "\n", "count": total,
            "parts": ", ".join(p.name for p in parts)}


def main() -> int:
    ap = argparse.ArgumentParser(description="生成兰台每日合订本")
    ap.add_argument("--date", default="", help="指定单日 YYYY-MM-DD（默认昨天+今天）")
    ap.add_argument("--repo", default=".", help="记忆仓库路径")
    ap.add_argument("--dry-run", action="store_true", help="只预览不写入")
    args = ap.parse_args()

    repo = Path(args.repo).resolve()
    dlog = repo / "daily-log"
    if not dlog.is_dir():
        print(f"[失败] 未找到 {dlog}")
        return 1

    check_python()
    ensure_git()

    if args.date:
        dates = [args.date]
    else:
        today = datetime.date.today()
        dates = [(today - datetime.timedelta(days=1)).isoformat(), today.isoformat()]

    if not pull_sync(repo):
        print("[失败] pull 校验失败（仓库状态异常），退出不改任何内容")
        return 1

    changed = 0
    for d in dates:
        r = build_merge(dlog, d)
        if not r:
            print(f"[跳过] {d}：无分文件（当日尚无写入或更早的旧制式），既有文件不动")
            continue
        target = dlog / f"{d}.md"
        if target.exists():
            old_lines = target.read_text(encoding="utf-8").splitlines()
            head = "\n".join(old_lines[:5])          # 页眉结构不绑死行号：前 5 行内找标记
            if MARKER not in head:
                print(f"[中止] {d}：目标已存在但非脚本生成的合订本（疑同日两制并存），不覆盖，请人工裁决")
                continue
            if target.read_text(encoding="utf-8") == r["content"]:
                print(f"[跳过] {d}：合订本已是最新（{r['count']} 条）")
                continue
        if args.dry_run:
            print(f"[DryRun] 将生成 {d}.md（{r['count']} 条，来源：{r['parts']}）")
            continue
        target.write_text(r["content"], encoding="utf-8")
        run_git(["add", "--", f"daily-log/{d}.md"], repo)
        staged = run_git(["diff", "--cached", "--quiet"], repo)
        if staged.returncode == 0:
            print(f"[跳过] {d}：生成内容与仓库一致（无暂存差异），无需提交")
            continue
        rc = run_git(["commit", "-m", f"[auto-merge] daily-log {d} 合订件（{r['count']} 条）"], repo)
        if rc.returncode != 0:
            print(f"[失败] {d} commit 被拒（pre-commit 钩子？请自查分文件内容）")
            return 1
        print(f"[合订] {d}.md ← {r['count']} 条（来源：{r['parts']}）")
        changed += 1

    if not args.dry_run and changed and has_remote(repo):
        if run_git(["push"], repo).returncode == 0:
            print("[推送] 已推 origin")
        elif run_git(["pull", "--rebase"], repo).returncode == 0 and run_git(["push"], repo).returncode == 0:
            print("[推送] rebase 后重推成功")
        else:
            run_git(["rebase", "--abort"], repo)
            print("[失败] 合订推送撞车，请报告发起人")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
