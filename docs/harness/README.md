# Cross-Client Harness Adapter Guide

本仓库面向 **Claude Code**、**Codex**、**Antigravity** 等多客户端设计。当某个技能提到“交互式选项确认”“子代理”“步骤列表”或“规则目录”时，按本表映射到当前客户端能力；若当前环境缺失对应能力，则使用最后一列的通用兜底方式。

## 能力映射表

| 能力 | Claude Code | Codex | Antigravity | 通用兜底 |
|---|---|---|---|---|
| **用户级 Skills 目录** | `~/.claude/skills/` | `~/.codex/skills/` | `~/.gemini/config/skills/`（或 `~/.gemini/antigravity/skills/`） | `~/.agents/skills/` |
| **用户级 Rules 目录** | `~/.claude/rules/*.md` | `~/.codex/AGENTS.md`（标记块） | `~/.gemini/config/rules/*.md` | 写入全局自定义指令 |
| **Plugin 清单** | `.claude-plugin/marketplace.json` | `.agents/plugins/marketplace.json` + `.codex-plugin/plugin.json` | 根目录 `plugin.json` | 手动复制 `skills/<name>` |
| **交互式选项确认** | `AskUserQuestion` | `request_user_input` | `ask_question` | 正文列出清晰编号选项供回复 |
| **子代理委派** | `Agent` | `spawn_agent` | `invoke_subagent`（`self` / `research`） | 串行执行或调用 `/maestro` |
| **进度步骤清单** | Todo 工具 | Plan / Checklist | `update_steps` | 在回复中维护简短阶段列表 |
| **本地脚本执行** | `Bash` | Shell 工具 | `run_command` | 按各技能“降级兜底”手工核查 |

## Codex 特别说明

- Codex 会忽略 `SKILL.md` frontmatter 中的 `disable-model-invocation: true`。凡声明该字段的技能，必须在 `agents/openai.yaml` 中同步配置 `policy.allow_implicit_invocation: false`（由 `scripts/validate_skills.py` 强制检查）。
- `agents/openai.yaml` 中的 `interface.default_prompt` 须包含 `$<技能名>`，以便在 Codex 中显式触发。
