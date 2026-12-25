# 工程派活 Brief 编写与验收清单

当通过 `maestro.py run work` 把明确边界的编码任务派给外部 CLI（Codex / Claude Code / Antigravity / OpenCode / Pi / ACP）时，按本指南编写 Brief 并完成验收。

---

## 一、编写自包含 Brief

外部 CLI **看不到**你和用户的对话历史。每一份 Brief 应聚焦**单一明确任务**，并包含以下 6 个要素：

```text
## 目标与背景
说明要解决什么问题、为什么这样改，以及当前代码现状（附精确文件路径）。

## 改动范围
列出允许修改或新增的文件与模块职责。

## 严禁触碰（Out of Scope）
明确哪些文件、公共接口、数据库结构或历史行为不要动；禁止顺手重构无关代码。

## 真实门禁命令
从仓库的 Makefile / package.json / pyproject.toml / AGENTS.md 核实真实命令后逐条写入，禁止臆测。
例：
- pytest tests/test_auth.py
- npm run typecheck

## 约束
- 仅修改当前工作目录内的文件。
- 严禁执行 git commit、git push、创建 PR/MR 或再次调用其他 Agent。
- 若遇到需要超出 Brief 范围才能完成的阻碍，停下来在报告中说明，不要自行扩大范围。

## 报告契约
在最后一条回复中给出：结果、改动清单、门禁验证结果、关键取舍、未完成项与需主控接手项。
```

> **提示**：Claude Code 会自动读取 `CLAUDE.md` 但不一定加载 `AGENTS.md`；若仓库关键规范写在 `AGENTS.md`，请把核心约束直接抄进 Brief。

---

## 二、结构化结果契约（`result.json`）

每次执行 `maestro.py run` 都会在 `--out-dir`（默认位于系统临时目录 `maestro-runs/` 下）原子写入 `result.json`：

- `schema`: `"maestro.result.v1"`
- `status`: `"completed"` / `"guard_triggered"` / `"failed"`
- `exitCode`: `0` 正常、`1` 前置拦截、`2` 执行失败、`3` 事后护栏触发
- `sessionId`: 形如 `<member>:<id>`，用于 `--resume` 增量返工
- `readOnly` / `readOnlyViolation`: 只读场景是否检测到目录或 `HEAD` 变动
- `headBefore` / `headAfter`: 核验对方是否擅自提交或切分支
- `touchedFiles`: 本次运行前后发生变化的全部文件列表
- `finalMessage`: 对方最终报告全文
- `problems`: 触发的护栏告警清单

---

## 三、独立验收清单（绝不轻信自报）

1. **先看护栏**：若退出码为 `3` 或 `headBefore != headAfter`，立刻检查工作树与 `git log`，绝不直接合入。
2. **先审测试改动**：在相信任何“测试全绿”之前，先检查对方是否弱化、跳过或篡改了已有测试断言。
3. **亲跑真实门禁**：由主控亲自执行 Brief 中列出的测试、类型检查、Lint 与构建命令。
4. **对照 Brief 审完整 Diff**：从 `touchedFiles` 入手，检查 `git diff` 与所有新建未跟踪文件，排查越界改动、遗留调试代码、危险权限或未清理的悬挂引用。
5. **显式披露取舍（Surface, Don't Absorb）**：对方若做出了未在 Brief 中指定的合理设计决定，或存在非阻塞小瑕疵，务必在向用户汇报时明确指出，不要静默吞掉。

---

## 四、返工、模型升级与合入

- **Fresh 重派 vs `--resume` 准则**：
  - **默认优先启新会话（Fresh）**：返工、重试或执行队列下一项时，优先基于干净上下文重派（带上原 Brief、本轮增量约束、上一轮报告摘要与当前分支状态），避免长对话上下文污染与前轮错误锚定。
  - **仅在强依赖现场状态时用 `--resume`**：例如需要复用对方未提交的中间修改、本地会话上下文成本极高，或同一轮小修小补。
- **降本与模型升级护栏**：默认使用该通道（Lane）的主力模型；仅当同一份 Brief 在主力模型上**连续两次未通过验收**、或用户显式指定时，才升级到更高成本模型，并在汇报中注明升级原因。
- **主控提交**：仅在全部门禁通过且 Diff 验收无误后，由你（主控）合入工作区并执行提交。若需求需要突破原 Brief 边界，先停下来向用户确认授权。
