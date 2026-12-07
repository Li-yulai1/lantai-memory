#!/usr/bin/env python3
# install_cron.py — 一条命令把「每日合订」装进系统级定时任务（脱离任何 agent 自动运行）
# 用法：
#   python tools/install_cron.py --repo /path/to/my-memory        # 安装（每 3 小时跑一次合订）
#   python tools/install_cron.py --query                          # 查任务装没装（别名 --status，只读）
#   python tools/install_cron.py --repo /path/to/my-memory --uninstall   # 卸载
# 行为：
#   Windows：schtasks /create（用户级任务，无需管理员）
#     /tr 只指向仓库内引导脚本 lantai-merge.cmd（install 时生成、uninstall 时清理），
#     完整命令与日志重定向收进该脚本（见 write_bootstrap_cmd 注释）
#   macOS / Linux：crontab 追加一行（幂等：已装过则跳过）
# 说明：
#   - 定时任务只跑 merge_daily_log.py（幂等、无差异时安静跳过），失败不丢数据——
#     push 失败时合订留在本地提交里，下次运行自动补推；
#   - 远端建议配 SSH 或凭据管理器，否则无人值守时 git push 可能卡在密码输入。
# 依赖：Python 3.8+（标准库，启动时运行时校验）
# 2026-11-29 OPT-04（lantai-ops 拍板落地）：军规 5 依赖探测补齐——版本门槛
#   ＋ schtasks/crontab/git 缺失时报安装指引而非裸 traceback
# 2026-11-29 lantai-ops-2 第二轮巡检 P1 修复：Windows /tr 超长——schtasks /tr 的
#   任务命令长度上限 261 字符（微软文档值），旧方案把完整命令内嵌进 /tr，中文长路径下拼出 526
#   字符（auditor-open 真跑实录），真实安装必失败。改法：/tr 只指向短路径引导脚本
#   lantai-merge.cmd，恒在 261 内。详见 write_bootstrap_cmd / install_windows 注释。
# 2026-11-29 OPT2-05（lantai-ops-2 拍板落地）：--query/--status 只读查询子命令——
#   装完可一条命令自查调度状态，无需翻文档或手敲 schtasks/crontab

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

TASK_NAME = "lantai-merge"
# 引导脚本（仓库根下的 lantai-merge.cmd）：install 时由 write_bootstrap_cmd() 生成，
# uninstall 时清理；/tr 只指向它（lantai-ops-2 巡检 P1 修复，见下方函数注释）
BOOTSTRAP_NAME = "lantai-merge.cmd"
# schtasks /tr 任务命令长度上限（微软文档值），超出即 /create 失败
# （依据＝lantai-ops-2 巡检 auditor-open 真跑实录：旧方案 526 字符远超此限）
TR_LIMIT = 261
MIN_PY = (3, 8)

DEP_HELP = {
    "git": "[失败] 未检测到 git。请先安装：https://git-scm.com/downloads\n       （Windows: winget install --id Git.Git -e；macOS: brew install git；Ubuntu: sudo apt install git）",
    "schtasks": "[失败] 未检测到 schtasks（Windows 计划任务工具）。属系统组件缺失，请从系统恢复或改用任务计划程序 GUI 手动创建（任务名 lantai-merge）。",
    "crontab": "[失败] 未检测到 crontab。请安装 cron（Ubuntu/Debian: sudo apt install cron；\n       macOS 可用 launchd 替代，参见 launchd 语法自行配置）。",
}


def check_python(version=None) -> None:
    v = tuple(version if version is not None else sys.version_info)[:3]
    if v < MIN_PY:
        print("[失败] 需要 Python %d.%d+，当前 %d.%d.%d。请升级后重试：https://www.python.org/downloads/"
              % (MIN_PY[0], MIN_PY[1], v[0], v[1], v[2]))
        sys.exit(1)


def ensure_deps(names) -> None:
    for n in names:
        if shutil.which(n) is None:
            if n in DEP_HELP:
                print(DEP_HELP[n])
            else:
                print(f"[失败] 未检测到 {n}，请先安装后重试。")
            sys.exit(1)


def run(cmd, dry=False, **kw):
    if dry:
        print("[dry-run] " + " ".join(cmd))
        return None
    try:
        return subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", **kw)
    except FileNotFoundError:
        print(f"[失败] 未检测到 {cmd[0]}，请先安装后重试。")
        sys.exit(1)


def _is_ascii(s: str) -> bool:
    try:
        s.encode("ascii")
    except UnicodeEncodeError:
        return False
    return True


def _get_acp():
    """系统 ANSI 代码页号（mbcs 编码的数值形式）；Windows 上恒可得，异常场合返回 None。"""
    try:
        import ctypes
        return ctypes.windll.kernel32.GetACP()
    except Exception:
        return None


def write_bootstrap_cmd(cmd_path: Path, python_exe: str, dry=False) -> bool:
    r"""生成（或 dry-run 时仅展示）Windows 引导脚本 lantai-merge.cmd。

    为什么需要这个文件（lantai-ops-2 第二轮巡检 P1 修复，2026-11-29）：
    - schtasks /tr 的任务命令长度上限 261 字符（微软文档值）；旧方案把「python 解释器 + 合订
      脚本 + --repo + 日志重定向」整条拼进 /tr，中文长路径下实测拼出 526 字符，
      超限一倍，schtasks /create 必失败（auditor-open 真跑实录）。
    - 改法：/tr 只指向本 .cmd（长度 ≈ 仓库路径 + 文件名 + 2 个引号，恒在 261 内）；
      完整命令与 ">> 日志 2>&1" 重定向全部收进 .cmd 文件内——文件内容不受 261
      限制，顺带规避 /tr 内嵌 >> 、& 等 cmd 元字符在 schtasks 解析层的歧义。
    - .cmd 内用 %~dp0（本文件所在目录＝记忆仓库根）相对寻址：记忆仓库整体搬家后
      计划任务无需重装照常工作（与「记忆仓自包含」的定位一致）；%~dp0 是运行时
      变量展开，不受文件编码影响（沙盒实测中文路径展开无损）。python 解释器仍
      写安装时的绝对路径——计划任务脱离交互环境，不能依赖 PATH 里的 python。
    - 编码＝「mbcs 写入 ＋ 首行 chcp 自洽」（2026-11-29 沙盒实测发现并验证）：
      cmd.exe 按当前控制台活动代码页解析 .cmd 文件内的字面量——chcp 65001 的
      终端下，按 ANSI(936) 写入的中文路径会被按 UTF-8 误读成乱码，if exist 判
      MISSING、python 启动报 "The system cannot find the path specified."，任务
      必失败；而计划任务运行时的代码页同样不可控。因此本文件按 mbcs（＝系统
      ANSI 代码页，CPython 内置 codec，不受 Python UTF-8 模式影响）写入，并在
      @echo off 后紧跟 "chcp <ACP> >nul"——cmd 逐行解析批处理、chcp 对后续行
      立即生效（沙盒实测：65001 环境下加此行后同一中文路径 FOUND），写入与解析
      代码页恒一致，初始代码页是多少都免疫。行尾 CRLF；注释行纯 ASCII。
    - 与 Unix 侧对称：crontab 行无长度限制、无需引导脚本，两侧行为语义一致——
      都是定时跑合订、日志都重定向到仓库根 lantai-merge.log、卸载都清干净自己
      安装的产物（.cmd 是安装产物随 uninstall 清理，.log 是运行产物保留排查）。
    """
    acp = _get_acp()
    entry = (f'"{python_exe}" "%~dp0tools\\merge_daily_log.py" '
             f'--repo "%~dp0." >> "%~dp0lantai-merge.log" 2>&1')
    lines = ["@echo off"]
    if acp:
        lines.append(f"chcp {acp} >nul")
    lines += [
        "rem lantai-merge.cmd - bootstrap for scheduled task 'lantai-merge'; task /tr points here",
        "rem Generated by tools/install_cron.py at install; removed by --uninstall. Do not edit by hand.",
        "rem Reason: schtasks /tr has a 261-char limit, so the full command lives in this file instead.",
        entry,
    ]
    if dry:
        print(f"[dry-run] 将在 {cmd_path} 生成引导脚本，内容如下（未落盘）：")
        for ln in lines:
            print(f"        | {ln}")
        return True
    content = "\r\n".join(lines) + "\r\n"
    try:
        with open(cmd_path, "w", encoding="mbcs", newline="") as f:
            f.write(content)
    except UnicodeEncodeError:
        print(f"[失败] 路径含系统 ANSI 代码页无法表示的字符，引导脚本无法生成：{cmd_path}")
        print("       请把记忆仓库与 Python 安装在与系统语言兼容的路径后重试。")
        return False
    except OSError as e:
        print(f"[失败] 引导脚本写入失败（{cmd_path}）：{e}")
        return False
    if not acp and not _is_ascii(entry):
        print(f"[提示] 未能取得系统代码页，且引导脚本含非 ASCII 内容（python 路径），")
        print("       代码页不匹配的环境下该路径可能被误读；若计划任务运行异常，")
        print("       请把 Python 安装到纯 ASCII 路径后重装。")
    return True


def query_windows() -> int:
    # OPT2-05：只读查询（schtasks /query /tn，任务不存在时返回码非 0）
    r = run(["schtasks", "/query", "/tn", TASK_NAME])
    if r is not None and r.returncode == 0:
        print(f"[在跑] 计划任务 {TASK_NAME}：")
        print("       " + (r.stdout or "").strip().replace("\n", "\n       "))
        return 0
    print(f"[未装] 未找到计划任务 {TASK_NAME}（安装：python tools/install_cron.py --repo .）")
    return 1


def query_unix() -> int:
    # OPT2-05：只读查询（crontab -l 过滤 lantai 合订行）
    r = run(["crontab", "-l"])
    hits = [ln.strip() for ln in (r.stdout or "").splitlines()
            if "lantai" in ln and "merge" in ln]
    if hits:
        print("[在跑] crontab 合订任务：")
        for ln in hits:
            print("       " + ln)
        return 0
    print("[未装] crontab 无 lantai 合订任务（安装：python tools/install_cron.py --repo .）")
    return 1


def install_windows(repo: Path, merge_script: Path, dry=False) -> int:
    # merge_script（本脚本同目录的合订脚本）只用于 main 处的存在性校验，Windows 侧不再
    # 内嵌进 /tr；Unix 侧 crontab 行仍直接内嵌（crontab 无长度限制），两侧行为语义对称。
    if not dry:
        existing = run(["schtasks", "/query", "/tn", TASK_NAME])
        if existing is not None and existing.returncode == 0:
            print(f"[跳过] 计划任务 {TASK_NAME} 已存在（schtasks），如需重装先 --uninstall。")
            return 0
    # 日志与 Unix 侧对称：任务输出重定向到仓库内日志文件（跟仓库走，便于排查）；
    # 重定向写进 lantai-merge.cmd，与 crontab 行内的 ">> <repo>/lantai-merge.log 2>&1" 对应。
    # 引导脚本按「.cmd 放仓库根 + %~dp0 相对寻址」工作，前提＝仓库自带 tools/merge_daily_log.py
    # （init_lantai.py 已随仓拷入五件工具）；从本包目录给其他仓库安装时前提不成立，
    # 显式报错而不是装出一个跑不起来的哑任务。
    in_repo_script = repo / "tools" / "merge_daily_log.py"
    if not in_repo_script.exists():
        print(f"[失败] 未找到 {in_repo_script}：引导脚本按仓库相对路径寻址，")
        print("       请先在记忆仓库内运行本脚本（tools/install_cron.py --repo .）。")
        return 1
    cmd_path = repo / BOOTSTRAP_NAME
    if not write_bootstrap_cmd(cmd_path, sys.executable, dry=dry):
        return 1
    # /tr 只指向短路径引导脚本：长度恒远小于 261（旧方案整命令内嵌，长中文路径下实测
    # 526 字符必失败）。/tr 值整体加引号是 schtasks 官方惯例写法，可正确承载含空格路径。
    tr = f'"{cmd_path}"'
    r = run(["schtasks", "/create", "/tn", TASK_NAME, "/tr", tr,
             "/sc", "hourly", "/mo", "3", "/f"], dry=dry)
    if dry:
        print(f"       /tr 长度 {len(tr)} 字符（schtasks /tr 上限 {TR_LIMIT}）")
        print("       （路径已解析为物理绝对路径，与命令行输入的写法可能不同）")
        print("[完成] dry-run 结束（未真实安装）")
        return 0
    if r is None or r.returncode != 0:
        print(f"[失败] schtasks 创建失败：{getattr(r, 'stdout', '')} {getattr(r, 'stderr', '')}")
        return 1
    print(f"[完成] Windows 计划任务已创建：{TASK_NAME}（每 3 小时自动合订）")
    print(f"       引导脚本：{cmd_path}（/tr 指向它，长度 {len(tr)}/{TR_LIMIT}）")
    return 0


def uninstall_windows(repo: Path, dry=False) -> int:
    r = run(["schtasks", "/delete", "/tn", TASK_NAME, "/f"], dry=dry)
    # 引导脚本与本计划任务同生共死（install 生成 → uninstall 清理）；
    # lantai-merge.log 是运行产物而非安装产物，保留供排查——与 Unix 侧卸载不动日志对称。
    cmd_path = repo / BOOTSTRAP_NAME
    if dry:
        if cmd_path.exists():
            print(f"[dry-run] 将删除引导脚本：{cmd_path}")
        print("[完成] dry-run 结束（未真实卸载）")
        return 0
    if cmd_path.exists():
        try:
            cmd_path.unlink()
            print(f"[完成] 引导脚本已清理：{cmd_path}")
        except OSError as e:
            print(f"[提示] 引导脚本删除失败（{e}），请手动删除：{cmd_path}")
    print("[完成] 计划任务已删除" if r.returncode == 0
          else "[提示] 未找到该计划任务（无需卸载）")
    return 0


def install_unix(repo: Path, merge_script: Path, dry=False) -> int:
    cur = run(["crontab", "-l"], dry=False) if not dry else None
    line = f"30 */3 * * * cd \"{repo}\" && \"{sys.executable}\" \"{merge_script}\" --repo \"{repo}\" >> \"{repo}/lantai-merge.log\" 2>&1"
    if not dry:
        existing = (cur.stdout or "").splitlines()
        if any("lantai" in ln and "merge" in ln for ln in existing):
            print("[跳过] crontab 中已有 lantai 合订任务，不重复安装。")
            return 0
        new = existing + ["", "# lantai: 每日合订（每 3 小时）", line]
        r = run(["crontab", "-"], dry=False, input="\n".join(new) + "\n")
        if r.returncode != 0:
            print(f"[失败] crontab 写入失败：{r.stderr}")
            return 1
    print(f"[完成] {'(dry-run) ' if dry else ''}crontab 每日合订任务：")
    print(f"       {line}")
    if dry:
        print("       （路径已解析为物理绝对路径，与命令行输入的写法可能不同）")
    return 0


def uninstall_unix(dry=False) -> int:
    if dry:
        print("[完成] dry-run 结束（未真实卸载）")
        return 0
    cur = run(["crontab", "-l"])
    if cur.returncode != 0:
        print("[提示] 无 crontab（无需卸载）")
        return 0
    keep = [ln for ln in (cur.stdout or "").splitlines()
            if not ("lantai" in ln and "merge" in ln) and ln != "# lantai: 每日合订（每 3 小时）"]
    r = run(["crontab", "-"], input="\n".join(keep) + "\n")
    print("[完成] crontab 任务已移除" if r.returncode == 0 else "[失败] crontab 写入失败")
    return 0 if r.returncode == 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="安装/卸载兰台合订定时任务（系统级，脱离 agent）")
    ap.add_argument("--repo", default=".", help="记忆仓库路径")
    ap.add_argument("--uninstall", action="store_true", help="卸载而非安装")
    ap.add_argument("--query", "--status", dest="query", action="store_true",
                    help="查询合订任务是否已安装（只读，不依赖 --repo）")
    ap.add_argument("--dry-run", action="store_true", help="只打印将执行的命令，不真实安装/卸载")
    args = ap.parse_args()

    repo = Path(args.repo).resolve()
    merge_script = Path(__file__).resolve().parent / "merge_daily_log.py"
    if not merge_script.exists():
        print(f"[失败] 找不到 {merge_script}")
        return 1

    check_python()
    ensure_deps(["git"] + (["schtasks"] if os.name == "nt" else ["crontab"]))

    if args.query:
        return query_windows() if os.name == "nt" else query_unix()
    if os.name == "nt":
        if args.uninstall:
            return uninstall_windows(repo, dry=args.dry_run)
        return install_windows(repo, merge_script, dry=args.dry_run)
    if args.uninstall:
        return uninstall_unix(dry=args.dry_run)
    return install_unix(repo, merge_script, dry=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
