---
name: git-commit
description: 用户要求“提交代码”“提交推送”、commit、commit and push、生成或润色提交信息、推送已有提交时使用。支持 Gitmoji、仓库规范和 Jira（含旧称 git-commit-jira），可推断单号与提交类型。只读历史、差异查询和单纯解决冲突不触发。
---

# Git Commit 生成器

普通提交只用 `/git-commit`，无需类型。仅 Jira 格式可选填 `[jira_id] [type]`。用户提及旧称 `git-commit-jira` 时按 Jira 处理，可用 `/git-commit AIME-18505 perf` 或 `/git-commit 按 Jira 格式，从分支推断单号`。遵循用户与仓库授权规则，先识别本次意图。

| 需求 | 执行范围 |
|---|---|
| 只生成或润色 message | 仅分析指定材料或范围，给出可复制的说明后结束，保持只读 |
| 提交、提交并推送 | 检查、拟稿、展示范围，再走四选一确认 |
| 仅推送 | 直接进入推送检查，保留未提交改动，不拟稿、不索要单号 |

## 检查工作区

需要检查工作区时，首条 Git 检查命令直接在目标仓库运行本技能的 [只读检查](scripts/inspect_git.py)，将 `<skill-dir>` 换成本文件所在目录。无需先跑 `git status` 或重复采集统计。脚本只读取本地状态，上游数据可能过期。

```text
python "<skill-dir>/scripts/inspect_git.py" --root . --with-diff
```

- 首轮复用同一份 UTF-8 JSON。摘要按文件分享约 10 KiB 总预算，`truncated` 表示片段不完整。大范围变更时片段可直接放在顶层 `files` 各项（`inline_excerpts`），空间不足时仅保留统计与跳过原因（`excerpts_omitted`），按需用 `--path` 聚焦。若清单和风险等元数据本身超限，保留完整检查结果并标记 `over_budget`，在本地解析后分批查看，勿凭截断输出确认范围。
- 输出含分支、HEAD、tracking、仓库规范文件（`repo_guides`）、Jira 与风格分析（`jira_candidates`、`jira_analysis`、`detected_style`）、文件列表、冲突以及自动跳过 lockfile/大文件/敏感文件的精简 diff 摘要（`diff_summary`）。`xy` 两列依次表示暂存区、工作区，`??` 是未跟踪文件。存在冲突或检查失败时暂停写操作。没有改动时仅在包含推送意图时继续推送检查。若用户指定了子集路径，可重复传 `--path <repo-relative-path>` 让范围与 Jira 重合度按目标路径计算；仅对被截断或需要细看的关键文件再按需补跑单文件 `git diff`。
- **无 Python / 脚本不可用兜底**：用 `git status --porcelain=v1 -uall`、`git ls-files -u`、`git branch --show-current`、`git log --no-merges -20 --oneline`、`git diff --cached --stat` 与 `git diff --stat` 人工核对，初始仓库允许无历史。仍须执行下述检查并说明未运行脚本。
- 优先采用用户指定范围。未指定且已有暂存时仅提交暂存内容，包括部分暂存的文件。无暂存时列出拟选文件，默认排除临时产物。范围外已有暂存内容时不得混入或擅自取消暂存，先说明并解决范围冲突。
- 用摘要核对拟提交版本，证据不足时按路径补查 `git diff --cached`、`git diff` 和未跟踪文件正文。大文件、生成物只提取关键变化。脚本标记的二进制、大文件、特殊文件和读取失败项需要单独核实，无法核实则排除或暂停。
- 检查凭据文件、私钥、密码、令牌及带密码的连接串。脚本仅做启发式筛查。先查顶层 `risks`（路径、来源、规则及可用行号）。`added` 表示命中变更行，`existing` 表示命中未改行，`unknown` 表示无法定位差异。暂存区相对 HEAD，工作区相对暂存区。所有来源均需复核。发现风险先暂停，只报路径、行号和风险类别，建议移除，未明确确认不得继续。对话和错误信息中均隐藏敏感值。

## 拟稿

先看用户指定的格式，再查 `AGENTS.md`、`CLAUDE.md` 和最近提交历史（结合 `jira_analysis.likely_jira`），简述选择依据。

- 用户指定 Jira 单号、要求 Jira 格式或要求从分支推断单号时，读取 [Jira 拟稿规则](references/jira.md)。仓库文档明确要求或 `jira_analysis.likely_jira` 为真（最近提交稳定采用 Jira 格式）时也自动按该规则处理。仅在分支名或零星历史中出现候选单号，不自动切换格式。
- 其他明确规范（如 Conventional Commits）按其格式拟稿，无需询问 Jira 单号。
- 无明确规范时默认使用 `:name: 简洁标题`。按核心意图查 [常用映射](references/gitmoji-mapping.md)，细分场景再查 [完整词典](references/gitmojis.md)。不因附带文档、测试或配置改变主类型。

标题正文约 30 个中文字符以内，说明解决的问题。小改动只写标题，复杂改动附 1–3 条要点。同一需求合并描述，多个独立需求提示拆分。

```text
:bug: 修复导出文件名乱码

1. 统一下载响应中的文件名编码
2. 补充中文与空格路径的回归用例
```

## 提交确认与执行

若仓库要求推送单独授权，四选一中的推送意向仅用于安排后续检查，本地提交后仍须另行确认推送。异步提问发出后等待明确回复，不以默认选项或超时作为同意。

同一轮先在正文用代码块展示完整 message，列出待暂存文件和已有暂存文件、总数、新文件、排除项、预期推送目标及风险。Jira 格式还需在确认区明确展示提交规范及识别依据、推荐/指定单号、推荐依据与提交类型（高可信度直接推荐并在本步统一确认，低可信度先提供候选列表）。

展示完毕后**必须立即完成四选一确认，严禁只输出“请确认下一步操作：”等引导语就结束回合**：

- **优先调用交互式单选工具**：只要当前工具列表中存在交互式提问/选择工具（如 `ask_question`、`AskUserQuestion`、`request_user_input_async`、`request_user_input`、`ask_followup_question` 等），必须在展示后的同一轮**实际发起工具调用**，传入以下 4 个选项供用户点击（工具会自动编号时不要重复加序号）。这是一次 **4 选 1 的分支操作决策**，不得以“简单确认用纯文本即可”为由跳过调用。
- **编号文字回退**：仅当当前环境确实没有此类工具，或工具调用失败时，才在正文中完整列出以下 `1.`–`4.` 编号选项并等待用户回复：

1. **仅提交** — 只执行本地提交。
2. **提交并推送** — 本地成功后按下节检查并推送。
3. **继续修改** — 调整单号、类型、文案或范围后重新展示并确认。
4. **取消** — 保持原状。

初始提交请求、默认选项、超时及沉默均不能替代四选一。在用户选择提交前不得 add、commit 或 push。

- 写入前复查 HEAD、范围和实际内容。仅提交暂存区时跳过 add。其余按确认清单用 `git --literal-pathspecs add -- "path"`，重命名要包含旧路径。再次核对暂存差异，出现变化或新风险时暂停并重新确认。
- 用独立参数传入 message，避免 shell 展开；正文含反引号、`$` 或紧凑编号列表时，优先用单引号（bash/zsh）或临时文件 `git commit -F <msg-file>`（提交后清理）。普通多段可用多个 `-m`。hook 失败时报告脱敏错误并停止，不用 `--no-verify`。成功后报告 hash、分支与说明。

```text
git commit -m ":bug: 修复导出文件名乱码" -m "1. 统一下载响应中的文件名编码"
```

## 推送检查

1. 优先运行只读预检脚本一次收口远端核对、拉取比较与未推送提交的敏感信息筛查（未配置上游且多远端时可传 `--remote <name>`）：
   ```text
   python "<skill-dir>/scripts/inspect_git.py" --root . --push-check
   ```
   根据返回的 `ready`、`reason`、`remote`、`target`、`ahead`/`behind`、`commits` 与 `secret_risks` 判定是否可推送：分离 HEAD、无提交、上游解析失败、已跟踪目标消失、远端领先/分歧（`behind > 0`）、无需推送（`ahead == 0`）或命中敏感风险时均暂停。
2. **无 Python / 脚本不可用兜底**：按原生命令核对 `tracking.remote` / `tracking.target` → `git ls-remote --heads <remote> refs/heads/<branch>` → `git fetch <remote> refs/heads/<branch>` → `git rev-list --left-right --count FETCH_HEAD...HEAD`（使用上游简写时始终加引号 `"@{u}"`）→ 检查 `FETCH_HEAD..HEAD` 提交摘要与敏感改动。
3. 纯推送须展示目标与待推送提交并获明确确认。仅当用户和仓库允许合并授权、已选「提交并推送」且目标与范围不变时无需重复确认。额外历史或目标变化须重新展示并确认。
4. 复核 HEAD 后执行 `git push <remote> HEAD:refs/heads/<branch>`。首次建立跟踪（`first_push: true`）时加 `-u`。不强推，不自动合并或变基。分别报告本地提交与推送结果。
