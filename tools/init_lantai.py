#!/usr/bin/env python3
# init_lantai.py — 初始化一个兰台记忆仓库
# 用法：
#   python tools/init_lantai.py                       # 在当前目录初始化（默认 agent: alice）
#   python tools/init_lantai.py --target ./my-memory --agents alice,bob --owner "张三"
# 依赖：Python 3.8+（标准库，启动时运行时校验）、git（启动时探测）
# 2026-11-29 A1（lantai-ops G1 批准方案A · Phase2 副本，生产零写入）：
#   军规 5 依赖探测（本文件为第二点位）——① 启动校验 Python>=3.8（check_python）；
#   ② 启动探测 git（ensure_git）：init 的定位是「无 git 也能先生成目录骨架」，
#   故缺失时报「如何安装」人话指引＋降级继续（跳过 git 步骤），而非裸 traceback；run_git 兜底捕获。
#   依据：auditor-tools 工具链审查报告 军规 5 对账行 + ③#2

import argparse
import datetime
import re
import shutil
import subprocess
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
PACK_ROOT = TOOLS_DIR.parent            # 开源包根（protocol/ templates/ 所在）
TODAY = datetime.date.today().isoformat()

BAD_NAME = re.compile(r"[^A-Za-z0-9_-]")
MIN_PY = (3, 8)

GIT_HELP = (
    "[提示] 未检测到 git。请先安装 git：\n"
    "       下载页：https://git-scm.com/downloads\n"
    "       Windows：winget install --id Git.Git -e   （或官网下载安装包）\n"
    "       macOS：brew install git；Ubuntu/Debian：sudo apt install git\n"
    "       装好后重开终端（让 PATH 生效）。"
)


def check_python(version=None) -> None:
    """运行时校验 Python 版本门槛 3.8+（军规 5；version 参数供测试注入）。"""
    v = tuple(version if version is not None else sys.version_info)[:3]
    if v < MIN_PY:
        print("[失败] 需要 Python %d.%d+，当前 %d.%d.%d。请升级后重试：https://www.python.org/downloads/"
              % (MIN_PY[0], MIN_PY[1], v[0], v[1], v[2]))
        sys.exit(1)


def ensure_git() -> bool:
    """启动时探测 git（军规 5）。init 允许无 git 完成文件骨架，故缺失时报安装指引
    并返回 False（后续跳过 git 步骤），不裸 traceback、也不拦死。"""
    if shutil.which("git") is not None:
        return True
    print(GIT_HELP)
    print("[提示] 本次将跳过 git 初始化（目录与文件骨架照常生成）；装好 git 后在仓库根手工执行：\n"
          "       git init && git add -A && git commit -m \"lantai: init memory repo\"")
    return False


def run_git(args: list, cwd: Path) -> int:
    try:
        r = subprocess.run(["git"] + args, cwd=str(cwd),
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        return r.returncode
    except FileNotFoundError:
        # 兜底（军规 5）：git 不可执行时报安装指引而非裸 traceback，返回非零码走既有警告分支
        print(GIT_HELP)
        return 1


def main() -> int:
    ap = argparse.ArgumentParser(description="初始化兰台记忆仓库")
    ap.add_argument("--target", default=".", help="目标目录（默认当前目录）")
    ap.add_argument("--agents", default="alice",
                    help="agent 标识列表，逗号分隔，如 alice,bob")
    ap.add_argument("--owner", default="发起人", help="发起人名字")
    ap.add_argument("--remote", default="", help="远端地址（可稍后 git remote add）")
    args = ap.parse_args()

    check_python()       # A1·军规 5：Python 3.8+ 运行时校验
    git_ok = ensure_git()  # A1·军规 5：git 缺失报「如何安装」＋降级继续（init 专属策略）

    agents = [a.strip() for a in args.agents.split(",") if a.strip()]
    for a in agents:
        if BAD_NAME.search(a):
            print(f"[失败] agent 标识只允许字母数字-_：{a}")
            return 1

    target = Path(args.target).resolve()
    target.mkdir(parents=True, exist_ok=True)
    proto = target / "AGENTS.md"
    if proto.exists():
        print(f"[中止] {proto} 已存在——该目录已初始化过，不覆盖。")
        return 1

    # 1. 目录骨架
    for d in ("daily-log", "projects", "knowledge", "profile"):
        (target / d).mkdir(exist_ok=True)

    # 2. 协议文件（模板占位符替换）
    tpl = (PACK_ROOT / "protocol" / "AGENTS.md").read_text(encoding="utf-8")
    agent_list = "\n".join(f"  - `{a}` — （在此填写该 agent 的职责域）" for a in agents)
    tpl = tpl.replace("{{OWNER}}", args.owner)
    tpl = tpl.replace("{{AGENT_LIST}}", agent_list)
    tpl = tpl.replace("{{REMOTE}}", args.remote or "（尚未配置；git remote add origin <地址>）")
    # 移除模板专用提示行与「模板」字样（占位符已全部替换完毕，对最终用户无意义）
    tpl = "\n".join(ln for ln in tpl.splitlines() if not ln.startswith("> 📌 使用前"))
    tpl = tpl.replace("# AGENTS.md · 记忆仓库协议（模板）", "# AGENTS.md · 记忆仓库协议")
    proto.write_text(tpl, encoding="utf-8")

    # 2b. 工具脚本拷入用户仓（记忆仓自包含：克隆到任何机器都能直接用，
    #     协议中的 python tools/log_append.py 等路径才真实有效）
    (target / "tools").mkdir(exist_ok=True)
    for py in sorted(TOOLS_DIR.glob("*.py")):
        dest = target / "tools" / py.name
        if not dest.exists():
            dest.write_text(py.read_text(encoding="utf-8"), encoding="utf-8")

    # 3. 索引与画像初始文件
    idx = target / "index.md"
    if not idx.exists():
        idx.write_text(
            "# 记忆索引\n\n> 想查什么去哪找。新主题/项目时随手更新本表。\n\n"
            "| 我想查什么 | 去哪找 |\n|---|---|\n"
            "| 接手规则 / 写入协议 / 安全红线 | AGENTS.md |\n"
            "| 发起人偏好 | profile/USER.md |\n"
            "| 某天干了什么 | daily-log/<日期>.<agent>.md |\n"
            "| 某项目当前状态 | projects/<项目>/HANDOFF.md |\n"
            "| 历史决策与验证 | projects/<项目>/LEDGER.md |\n"
            "| 沉淀的真事实 | knowledge/<主题>.md |\n",
            encoding="utf-8")
    up = target / "profile" / "USER.md"
    if not up.exists():
        up.write_text(
            "# 用户指定记忆\n\n> 发起人确认过的偏好/事实才写入本文件。\n\n"
            "- （示例）代码风格：...\n", encoding="utf-8")
    mp = target / "profile" / "MEMORY.md"
    if not mp.exists():
        mp.write_text(
            "# 系统推断记忆\n\n> 跨项目稳定的环境事实。\n\n"
            "- （示例）操作系统：...\n", encoding="utf-8")

    # 4. git 初始化与首次提交（分支名不假设 master/main，动态跟随）
    #    A1：git 缺失时整个 git 段跳过（ensure_git 已给安装指引），不再裸抛 FileNotFoundError
    if git_ok:
        if not (target / ".git").exists():
            rc = run_git(["init"], target)
            if rc != 0:
                print("[警告] git init 失败（原因见上方输出），目录已生成，请手工 git init")
        run_git(["add", "-A"], target)
        run_git(["commit", "-m", "lantai: init memory repo"], target)
        if args.remote:
            run_git(["remote", "add", "origin", args.remote], target)
            run_git(["push", "-u", "origin", "HEAD"], target)

    # 5. 下一步指引（工具已随仓拷入 tools/，在仓库根直接 python tools/<脚本>.py 即可）
    # （提示行：Path.resolve() 会把目录联接/junction 解析为物理盘符，输入写法与显示可能不同）
    print(f"""[完成] 兰台仓库已初始化：{target}
（路径已解析为物理绝对路径，与你在命令行输入的写法可能不同，属正常）

下一步：
1. 编辑 AGENTS.md：把「（在此填写该 agent 的职责域）」补成实际职责；
2. 让你的 agent 在每次会话开工时读本仓库的 AGENTS.md（多数 CLI agent 会自动读取仓库根的 AGENTS.md）；
3. 干完活由 agent 执行（在仓库根目录）：
   python tools/log_append.py --agent {agents[0]} --text "<流水>"
4. 让合订自动跑（系统级定时，脱离 agent）：
   python tools/install_cron.py --repo .
5. （可选）把协议挂钩到各家入口：Claude Code 读仓库根即可；Codex 复制到 ~/.codex/AGENTS.md；Gemini 复制到 ~/.gemini/GEMINI.md。""")
    return 0


if __name__ == "__main__":
    sys.exit(main())
