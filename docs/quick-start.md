# 快速上手（约 30 分钟，含装定时任务与配置远端凭据）

## 你需要

- git（能跑 `git pull / commit / push` 即可）
- Python 3.8+（只用标准库，无需 pip install）
- 一个能读写文件、能执行命令的 AI 编程助手（Claude Code / Codex / Gemini CLI / 自建 harness 均可）
- lantai-memory 本包：`git clone https://gitee.com/li-yulai1/lantai-memory.git`

> Windows 中文环境提示：若脚本输出出现乱码，在命令前加 `set PYTHONUTF8=1`（或执行一次 `setx PYTHONUTF8 1` 永久生效）——脚本本身已做编码兑底，此项为控制台显示优化。

## 第 1 步：建你自己的记忆仓库（3 分钟）

```bash
git init my-memory && cd my-memory

# 用本包的初始化脚本（--agents 填你的 agent 标识，建议纯英文；
# 路径按本包实际克隆位置调整，下例假定 lantai-memory 与 my-memory 同级）
python lantai-memory/tools/init_lantai.py \
    --target . --agents alice,bob --owner "你的名字"
```

路径含空格时请整体用双引号包裹（含 `--target` 与本包脚本路径）。

生成：`AGENTS.md`（协议）＋ `index.md`（速查）＋ `tools/`（五个工具脚本随仓拷入，记忆仓自包含），并完成首次 commit；`daily-log/ projects/ knowledge/ profile/` 四个目录在各自首次写入时自动创建（git 不跟踪空目录，init 不预建空骨架）。

## 第 2 步：把协议挂到 agent 能读到的地方（5 分钟）

各家 CLI 的发现规则不同，任选适合你的方式：

| Agent | 做法 |
|---|---|
| Claude Code | 仓库根的 `AGENTS.md` 会自动读取；若你已有 `CLAUDE.md`，它默认优先读后者——把本协议内容并入 `CLAUDE.md` 即可 |
| Codex | 复制到 `~/.codex/AGENTS.md`，或在仓库根 |
| Gemini CLI | 复制为仓库根 `GEMINI.md` 或 `~/.gemini/GEMINI.md` |
| 其他 | 只要「会话开始时自动读仓库某个固定文件」就行，把 AGENTS.md 放那个位置 |

## 第 3 步：跑通第一条记忆（5 分钟）

对你的 agent 说：

> 请在本仓库按 AGENTS.md 协议工作。完成后用标准收尾命令记录流水。

agent 干完活会执行（协议第四节规定了这个动作；在仓库根目录运行，工具已随仓拷入）：

```bash
python tools/log_append.py --agent alice \
    --text "完成 xx 模块重构，根因是 yyy，验证 zzz"
```

你会看到：`daily-log/<今日>.<agent>.md` 多了一行带 UTC 时间戳的流水（时间戳为 UTC，分文件命名的日期按本地时区），并自动提交（已配置远端则自动推送；尚未配置则先本地提交，事后补推）。

## 第 4 步：给项目建档案（4 分钟）

在 `projects/<项目名>/` 下放两个文件（模板在 `templates/`）：

- `HANDOFF.md`——交接档案：下一个会话/下一个 agent 接手时先读它，就知道项目在哪、下一步干嘛；
- `LEDGER.md`——决策账本：每条 = 依据 / 预期vs实际 / 验证 三件套。**裸流水账无法复用，三件套才能迁移**。

## 第 5 步：让合订自动跑（4 分钟）

合订脚本是幂等的普通程序，任何系统调度器都能跑。一条命令装成**系统级定时任务**（脱离任何 agent，关掉所有 AI 工具照常运行）：

```bash
python tools/install_cron.py --repo .
```

- Windows 创建计划任务（用户级，无需管理员）；macOS / Linux 写入 crontab（每 3 小时的第 30 分钟）
- 先看会执行什么再装：加 `--dry-run`；查任务装没装：`--query`（别名 `--status`）；卸载：`--uninstall`
- 任务只跑合订（幂等，无新内容时安静跳过）；push 失败不丢数据——合订保留在本地提交里，下次运行自动补推
- 远端建议配 SSH 或凭据管理器，否则无人值守的 git push 可能卡在密码输入

不装定时也能用：合订是幂等的，agent 收尾时顺手跑一遍、或人手动跑，效果等价；定时只是让「忘了跑」这件事消失。

## 第 6 步（可选）：语义检索

文件 + git 就能跑完整流程。若你还想要自然语言检索（「上次那个登录超时的 bug 怎么修的」）：

```bash
# 自建一个 Hindsight 服务（本地，数据不出机），然后：
python tools/sync_to_hindsight.py
```

索引只是派生物——**权威源永远是 git 仓库**，索引删了随时重建。服务不在线时同步脚本静默跳过，不影响任何主流程。

## 日常节奏（此后每次会话）

```
agent 开工：git pull → 读 AGENTS.md → 读 index.md → 读相关 projects/*/HANDOFF.md → 复述任务
agent 收尾：更新 HANDOFF/LEDGER → log_append.py 记流水 → push
```

上下文会压缩、会话会结束、模型会换代——但这套节奏跑下去，记忆一直在仓库里。

## 常见问题

**Q：多个 agent 会不会把仓库写乱？**
协议就是为这个设计的：各家只追加自己的分文件（永不改历史）；共享文件 git 无法自动合并时停下报告人裁决；push 撞车自动 rebase。git 的二十年并发治理经验替你兜底。

**Q：不接 AI 助手，能当个人知识库用吗？**
能，仓库结构本身就是一套极简个人 wiki（流水/项目/知识/画像四层）。只是协议里防注入、追加纪律等条款是为 agent 写的。

**Q：为什么不用现成的记忆产品（Mem0/Letta/…）？**
可以共存。兰台管的是「治理层」（谁写、写什么、怎么协作），产品管的是「存储/检索层」。仓库在手，随时可以把内容同步进任何记忆产品——`sync_to_hindsight.py` 就是个例子。反过来，只有产品没有治理，记忆会变成没人敢信的垃圾场。

> AI生成
