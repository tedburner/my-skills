---
name: maestro
description: 统一编排本机已安装的 AI 编程 CLI（Codex、Claude Code、Antigravity、OpenCode、Pi 及任意 ACP 后端）：支持多模型独立出方案、看方案挑刺、审改动、随口咨询，以及结构化 Brief 派活、工作通道（Lanes）路由、队列调度与主控验收合入。用户说“让 Codex/Claude/Gemini/OpenCode/Pi 审一下或做这块”“多模型协作”“独立出一份方案”“配置派活通道/Lanes”“派给外部 CLI 实现并验收”时触发。任务极小可直接完成或用户明确要求由当前助手亲自编写时不触发。
---

# Maestro 指挥家

你是**主控编排者（Orchestrator）**。无论你当前运行在哪个模型上，**目标拆解、事实核实、Diff 验收与最终提交**都由你负责；外部 CLI 只负责提供独立视角或在边界内编码实现。

统一入口（纯 Python 3.9+ 标准库，无第三方依赖）：

```text
python3 "<skill-dir>/scripts/maestro.py" <子命令>
```

> Windows 上若无 `python3`，替换为 `python` 或 `py -3`；`<skill-dir>` 为本 `SKILL.md` 所在目录。若当前运行在沙箱内，执行 `run` / `test` / `models` 时需申请在沙箱外运行。

---

## 核心红线

1. **先授权后派发**：只在用户点名外部模型、明确同意多模型协作或同意派活时调用；绝不悄悄外包或静默替换用户点名的模型。
2. **主控独自提交**：外部助手严禁 `git commit` / `git push` / 开 MR。任何写入类派活回来后，必须由你亲自重跑验证门禁、通读完整 Diff，确认无越界后再由你提交。
3. **结论当线索，不盲信自报**：审方案、审改动或派活回来的报告（含“测试已通过”）一律视为线索，必须回代码库核实并亲跑门禁；汇报时向用户说明哪些出自外部模型、哪些已由你核实。
4. **严格边界与信任门禁**：
   - 只读场景（`plan` / `check` / `review` / `ask`）自动启用原生只读模式与事后目录指纹校验（`readOnlyViolation`）。
   - 写入场景（`work`）默认拦截脏工作区，要求交给干净目录或独立 worktree。
   - 项目级 `.maestro/config.json` 通道配置采用 SHA-256 信任校验，未经用户审阅并执行 `lane approve` 时默认拒绝调度（fail closed）。
5. **不猜按量计费模型**：OpenCode 等多供应商 CLI 未配置默认模型时，必须向用户确认可用模型列表，不得擅自猜测。

---

## 快速路由：先判断用户意图

首次使用或尚未初始化时，先运行一次扫描（耗时不足 1 秒）：

```text
python3 "<skill-dir>/scripts/maestro.py" setup
python3 "<skill-dir>/scripts/maestro.py" show
```

随后按意图选择对应路径：

| 用户意图 | 模式 / 命令 | 按需阅读参考 |
|---|---|---|
| 出方案、看方案、审改动、随便问、多模型并行对比 | **轻量协作**：`run plan\|check\|review\|ask <目录> <任务>` | `scenes/*.md`（脚本自动加载） |
| 把明确编码任务派给外部 CLI 实现、返工或验收合入 | **工程派活**：写结构化 Brief → `run work <干净目录> <brief文件>` → 验收并提交 | [references/brief-and-review.md](references/brief-and-review.md) |
| 连续执行多步编码队列 | **队列派活**：逐项 `run work`，约束前传与终审 | [references/multi-task-queues.md](references/multi-task-queues.md) |
| 配置按任务类型路由（`feature` / `tests` / `ui` 等 Lanes） | **通道配置**：`setup --usage` → 提案确认 → `lane set` | [references/fleet-and-lanes.md](references/fleet-and-lanes.md) |
| 接入自定义 CLI / ACP 后端或独立环境变量文件 | **后端扩展**：`member <名> <类型> <命令>` | [references/backends-and-acp.md](references/backends-and-acp.md) |

---

## 模式一：轻量多模型协作（Scenes）

内置 6 个场景（位于 `scenes/`，用户可在 `~/.config/maestro/scenes/` 放自定义 `.md` 覆盖或扩展）：

- `plan`（只读）：独立出方案。**不要把你的方案喂给对方**，各自独立构思后由你对照核实并合成。
- `check`（只读，最多 2 轮）：帮我看方案。把方案全文、目标与已排除做法交给对方挑事实出入和风险。
- `review`（只读、禁跑项目代码，最多 2 轮）：审改动。自动附带 `git diff HEAD` 及新建文件（也可用 `--diff main` 指定基线）。
- `ask`（只读）：遇到疑难报错或架构取舍时随口听取第二意见。
- `challenge`（独立 worktree 跑证）：对抗挑刺。让外部模型用真实命令或最小复现脚本尝试击穿改动，**仅保留有失败输出证据的 Finding**，由主控重跑复核后采纳。

常用调用示例：

```text
python3 "<skill-dir>/scripts/maestro.py" run review . "核对本次重构的边界条件与并发风险" --to codex
python3 "<skill-dir>/scripts/maestro.py" run plan . "设计多租户缓存失效方案" --to antigravity --effort high
python3 "<skill-dir>/scripts/maestro.py" run check . "复核修改后的方案" --resume codex:<session-id>
```

- **跳过自己**：若 `show` 中未自动标出“你自己”，调用时加 `--me <你的成员名>`。
- **多模型并行**：用户同时点名多个模型时，分别带 `--to <成员>` 并行发起，全部返回后逐条核实并汇总对比。
- **一次性 vs 持久化**：仅本次生效加 `--model` / `--effort` / `--variant`；永久修改默认顺位或模型用 `set <场景> ...`。

---

## 模式二：工程派活与验收闭环（Work & Lanes）

适用于边界清晰、可独立验证的编码实现任务。执行前请阅读 [references/brief-and-review.md](references/brief-and-review.md)，完整遵循 5 步闭环：

1. **写自包含 Brief**：对方看不到当前对话。写清目标、现状、改动范围、不可触碰区域、项目**真实**门禁命令（从仓库配置确认，不臆测）、不提交要求与报告契约。
2. **在干净目录派发**：优先使用独立 `git worktree` 或干净副本；按需通过 `--lane <通道>` 或 `--to <成员>` 派发：
   ```text
   python3 "<skill-dir>/scripts/maestro.py" run work /path/to/worktree brief.txt --lane feature
   ```
3. **读取 `result.json`**：每次 `run` 都会原子写入 `result.json`（含 `status`、`sessionId`、`touchedFiles`、`readOnlyViolation`、`finalMessage`、`problems`）。退出码 `3` 表示触发了只读或擅自提交护栏，必须立即审查工作树。
4. **独立验收**：亲自重跑项目测试/构建/Lint 门禁，对照 Brief 通读全部 Diff（含未跟踪文件与测试改动）。
5. **返工或合入**：需返工时用 `--resume <member:session-id>` 发送增量修正 Brief；全部通过后由**你**合并并提交，同时向用户显式汇报对方做出的关键设计取舍。

---

## 降级兜底

若当前环境缺少 Python 3.9+，不得跳过安全门禁：
1. 如实告知用户无法运行 `maestro.py` 自动化校验（无目录指纹、冷却与 `result.json` 保障）；
2. 仅在用户明确确认后，按 [references/backends-and-acp.md](references/backends-and-acp.md) 中的原生只读/沙箱命令手工调用目标 CLI，并在结束后手工执行 `git status` 与 `git diff` 核验。
