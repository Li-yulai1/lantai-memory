#!/usr/bin/env python3
# sync_to_hindsight.py — 记忆仓库 → 语义索引服务单向同步（可选件）
# 用法：
#   python tools/sync_to_hindsight.py                       # 同步全部核心文件
#   python tools/sync_to_hindsight.py --file projects/foo/HANDOFF.md   # 单文件
# 纪律：
#   1. 单向：仓库是唯一权威源，索引只是派生物，可随时删除重建；
#   2. document_id = 文件路径#节标题，召回后必须回读仓库原文；
#   3. 索引服务不在线时跳过并提示（exit 0），不影响主链——agent 直接读文件永远可用。
# 依赖：Python 3.8+（标准库 urllib，无第三方包）；索引服务默认按 Hindsight API 适配
#       （https://github.com/vectorize-io/hindsight），其他兼容服务自配 --api-url/--bank。
# 2026-11-29 OPT-04（lantai-ops 拍板落地）：军规 5 依赖探测补齐——版本门槛运行时校验
#   （git 探测不适用本脚本：纯 HTTP 同步不调 git）

import argparse
import datetime
import json
import re
import sys
import urllib.request
import urllib.error
from pathlib import Path

MIN_PY = (3, 8)


def check_python(version=None) -> None:
    v = tuple(version if version is not None else sys.version_info)[:3]
    if v < MIN_PY:
        print("[失败] 需要 Python %d.%d+，当前 %d.%d.%d。请升级后重试：https://www.python.org/downloads/"
              % (MIN_PY[0], MIN_PY[1], v[0], v[1], v[2]))
        sys.exit(1)


def http_json(url, method, payload, timeout):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser(description="同步兰台仓库到语义索引服务（可选件）")
    ap.add_argument("--repo", default=".", help="记忆仓库路径")
    ap.add_argument("--api-url", default="http://127.0.0.1:9077",
                    help="索引服务地址（示例值，按你的实际部署修改）")
    ap.add_argument("--bank", default="lantai", help="目标 bank 名")
    ap.add_argument("--file", default="", help="只同步指定文件（仓库相对路径）")
    args = ap.parse_args()

    repo = Path(args.repo).resolve()

    check_python()

    # 在线探测：不在线则跳过（主链不受影响）
    try:
        http_json(f"{args.api_url}/health", "GET", None, 5)
    except Exception:
        print(f"[跳过] 索引服务不在线（{args.api_url}）——仓库主链不受影响，下次例程再同步。")
        return 0

    # 同步清单：profile ＋ 各项目的 HANDOFF/CORE-FACTS/LEDGER ＋ knowledge 全部
    files = []
    if args.file:
        files = [args.file]
    else:
        for rel in ("profile/USER.md", "profile/MEMORY.md"):
            if (repo / rel).exists():
                files.append(rel)
        for proj in sorted((repo / "projects").glob("*/")) if (repo / "projects").is_dir() else []:
            for name in ("HANDOFF.md", "CORE-FACTS.md", "LEDGER.md"):
                rel = f"projects/{proj.name}/{name}"
                if (repo / rel).exists():
                    files.append(rel)
        for k in sorted((repo / "knowledge").glob("*.md")) if (repo / "knowledge").is_dir() else []:
            files.append(f"knowledge/{k.name}")
    # daily-log 不同步：量大事短，会话记忆各家 bank 自管

    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    total = 0
    for rel in files:
        path = repo / rel
        raw = path.read_text(encoding="utf-8")
        # 按 "## " 切节；无二级标题的整文件作一条
        sections = re.split(r"(?m)^## ", raw)
        items = []
        if len(sections) <= 1:
            if raw.strip():
                items.append({"title": "(全文)", "body": raw.strip()})
        else:
            for s in sections[1:]:
                lines = re.split(r"\r?\n", s, 1)
                title = lines[0].strip()
                body = lines[1].strip() if len(lines) > 1 else ""
                if body:
                    items.append({"title": title, "body": body})
        if not items:
            print(f"[跳过] 无有效节：{rel}")
            continue
        mem_items = [{"content": f"【lantai {rel}#{it['title']}】\n{it['body']}",
                      "timestamp": ts, "tags": ["source:lantai"],
                      "document_id": f"{rel}#{it['title']}"} for it in items]
        try:
            from urllib.parse import quote
            r = http_json(f"{args.api_url}/v1/default/banks/{quote(args.bank, safe='')}/memories",
                          "POST", {"items": mem_items, "async": True}, 30)
            print(f"[同步] {rel} ：{len(items)} 节 → operation_id={r.get('operation_id')}")
            total += len(items)
        except urllib.error.URLError as e:
            print(f"[失败] {rel} ：{e}")
    print(f"完成：共同步 {total} 节到 bank={args.bank}（后台抽取中，稍候可召回）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
