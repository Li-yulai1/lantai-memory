#!/usr/bin/env python3
# log_append.py — 追加一条流水到自己的分文件，并提交推送（兰台标准收尾命令）
# 用法：
#   python tools/log_append.py --agent alice --text "修复了登录超时 bug"
#   echo "..." | python tools/log_append.py --agent alice          # 从 stdin 读（防中文转义问题）
# 行为（与协议 AGENTS.md 第四节一致）：
#   pull 校验 → 追加一行（带 UTC 时间戳）→ commit → push
#   push 撞车 → pull --rebase → 重推；仍失败则保留本地提交并报告，下次收尾补推
# 依赖：Python 3.8+（标准库，启动时运行时校验）、git（启动时探测）
# 2026-11-29 A1（lantai-ops G1 批准方案A · Phase2 副本，生产零写入）：
#   军规 5 依赖探测——① 启动校验 Python>=3.8（check_python，此前只在文档/注释声明）；
#   ② 启动探测 git（ensure_git），缺失报「如何安装」人话指引并退出，而非裸抛
#   FileNotFoundError 全栈 traceback；run_git 再兜底捕获同类异常。
#   依据：auditor-tools 工具链审查报告 军规 5 对账行 + ③#2（沙盒清 PATH 实锤）

import argparse
import datetime
import re
import shutil
import subprocess
import sys
from pathlib import Path

BAD_NAME = re.compile(r"[^A-Za-z0-9_-]")
MIN_PY = (3, 8)

GIT_HELP = (
    "[失败] 未检测到 git，本命令无法继续。请先安装 git：\n"
    "       下载页：https://git-scm.com/downloads\n"
    "       Windows：winget install --id Git.Git -e   （或官网下载安装包）\n"
    "       macOS：brew install git；Ubuntu/Debian：sudo apt install git\n"
    "       装好后重开终端（让 PATH 生效）再重试本命令。"
)


def check_python(version=None) -> None:
    """运行时校验 Python 版本门槛 3.8+（军规 5；version 参数供测试注入）。"""
    v = tuple(version if version is not None else sys.version_info)[:3]
    if v < MIN_PY:
        print("[失败] 需要 Python %d.%d+，当前 %d.%d.%d。请升级后重试：https://www.python.org/downloads/"
              % (MIN_PY[0], MIN_PY[1], v[0], v[1], v[2]))
        sys.exit(1)


def ensure_git() -> None:
    """启动时探测 git（军规 5）：缺失时报安装指引而非裸 traceback。"""
    if shutil.which("git") is None:
        print(GIT_HELP)
        sys.exit(1)


def run_git(args: list, cwd: Path, check: bool = False) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git"] + args, cwd=str(cwd), capture_output=True,
                              text=True, encoding="utf-8", errors="replace", check=check)
    except FileNotFoundError:
        # 兜底（军规 5）：极端情况下启动探测通过但执行时找不到 git（如 PATH 中途被改），
        # 统一报安装指引，不再裸抛 FileNotFoundError
        print(GIT_HELP)
        sys.exit(1)


def has_remote(repo: Path) -> bool:
    """无远端（本地仓库）时跳过 pull/push，不误报。"""
    r = run_git(["remote"], repo)
    return r.returncode == 0 and bool(r.stdout.strip())


def safe_print_env():
    """跨平台打印兑底：GBK 控制台/重定向环境下不可编码字符不致崩溃（军规 3）。"""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors="replace")
        except Exception:
            pass


def pull_sync(repo: Path) -> bool:
    """pull 校验：先 ff-only，失败则 rebase；都不行则报告异常（不动任何内容）。无远端直接通过。"""
    if not has_remote(repo):
        return True
    r = run_git(["pull", "--ff-only"], repo)
    if r.returncode == 0:
        return True
    r = run_git(["pull", "--rebase"], repo)
    if r.returncode == 0:
        return True
    run_git(["rebase", "--abort"], repo)
    print("[失败] pull 校验失败（仓库状态异常，可能有未合并冲突），请按 AGENTS.md 第四节人工处理。")
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description="追加兰台流水")
    ap.add_argument("--agent", required=True, help="agent 标识（字母数字-_）")
    ap.add_argument("--text", default="", help="流水内容（或用 stdin 传入）")
    ap.add_argument("--repo", default=".", help="记忆仓库路径（默认当前目录）")
    args = ap.parse_args()

    check_python()   # A1·军规 5：Python 3.8+ 运行时校验
    ensure_git()     # A1·军规 5：git 缺失报「如何安装」，不裸 traceback

    agent = args.agent.strip()
    if BAD_NAME.search(agent):
        print("[失败] agent 标识只允许字母数字-_")
        return 1
    text = args.text.strip()
    if not text and not sys.stdin.isatty():
        text = sys.stdin.read().strip()
    if not text:
        print("[失败] 流水内容为空（--text 或 stdin 提供）")
        return 1
    # 流水单行化：内容里的换行压缩为分号，避免破坏「一条一行」的机械合并纪律
    text = re.sub(r"\s*[\r\n]+\s*", "; ", text)

    repo = Path(args.repo).resolve()
    safe_print_env()
    today = datetime.date.today().isoformat()
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    dlog = repo / "daily-log"
    dlog.mkdir(parents=True, exist_ok=True)
    part = dlog / f"{today}.{agent}.md"

    # 1. pull 校验
    if (repo / ".git").exists() and not pull_sync(repo):
        return 1

    # 2. 追加（首建时写头）
    if not part.exists():
        part.write_text(f"# {agent} 流水 · {today}\n\n", encoding="utf-8")
    with part.open("a", encoding="utf-8") as f:
        f.write(f"- [{ts}] {text}\n")

    # 3. commit → push
    run_git(["add", "--", f"daily-log/{today}.{agent}.md"], repo)
    r = run_git(["commit", "-m", f"流水({agent})：{today} 一条"], repo)
    if r.returncode != 0:
        print("[失败] commit 被拒，请检查 git 钩子/敏感扫描，或内容是否与上次重复。")
        return 1
    if not has_remote(repo):
        print(f"[完成] daily-log/{today}.{agent}.md ← 1 条（{ts}）——本地提交（无远端，未推送）")
        return 0
    r = run_git(["push"], repo)
    if r.returncode == 0:
        print(f"[完成] daily-log/{today}.{agent}.md ← 1 条（{ts}）")
        return 0
    # push 撞车：rebase 后重推
    r = run_git(["pull", "--rebase"], repo)
    if r.returncode != 0:
        run_git(["rebase", "--abort"], repo)
        print("[报告] 推送撞车且无法自动 rebase——本地提交已保留，请人工合并后重推。")
        return 1
    r = run_git(["push"], repo)
    if r.returncode == 0:
        print(f"[完成] rebase 后推送成功，daily-log/{today}.{agent}.md ← 1 条（{ts}）")
        return 0
    print("[报告] 二次推送仍失败（远端不可达？）——本地提交已保留，下次收尾补推。")
    return 2


if __name__ == "__main__":
    sys.exit(main())
