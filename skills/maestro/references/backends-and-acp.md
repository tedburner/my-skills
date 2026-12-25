# 后端适配细节与 ACP 扩展指南

`maestro.py` 内置 **5 个原生精细适配后端**与 **1 套通用 ACP（Agent Client Protocol）客户端**，所有内置注册项位于 `scripts/backends.json`。

---

## 一、5 个原生后端权限与沙箱策略

| 后端 `kind` | 默认成员 ID | 只读场景（`plan`/`check`/`review`/`ask`） | 写入场景（`work`） | 会话续聊 |
|---|---|---|---|---|
| `codex` | `codex` | `sandbox_mode="read-only"`（硬沙箱） | `sandbox_mode="workspace-write"` | `codex exec resume <id>` |
| `claude` | `claude` | `--permission-mode plan --allowedTools Read,Glob,Grep` | POSIX：`acceptEdits` + 内置沙箱；Windows：`bypassPermissions` | `--resume <id>` |
| `agy` | `antigravity` | 提示词约束 + Git 目录指纹校验（`readOnlyViolation`） | `--settings '{"agentMode":"auto"}'` | `--conversation <id>` |
| `opencode` | `opencode` | `--agent plan`（**绝不**加 `--auto`） | `--agent build --auto`（新会话必须指定 `model`；2.x 自动拼接 `#variant`） | `--session <id>` |
| `pi` | `pi` | `--mode json --no-approve --tools read,grep,find,ls` | `--mode json --no-approve`（Pi 无 OS 沙箱，依赖 Diff 验收） | `--session <id>` |

> **所有后端统一护栏**：无论后端是否支持硬沙箱，`maestro.py` 都会在运行前后对目录做 Git Porcelain / 文件指纹快照，检测 `HEAD` 变更与只读违规，并在触发时以退出码 `3` 告警。

---

## 二、ACP 协议与内置 ACP 成员

`backends.json` 已预置常见支持 ACP 的 CLI（安装并登录后运行 `maestro.py setup` 即可自动识别）：
- `gemini`（Gemini CLI：`gemini --acp`）
- `grok`（Grok Build：`grok agent stdio`）
- `hermes`（Hermes Agent：`hermes acp`）
- `dsh`（DeepSeek Harness：`dsh --profile acp`）
- `codebuddy`（CodeBuddy：`codebuddy --acp`）
- `qwen`（Qwen Code：`qwen --acp`）
- `kimi`（Kimi Code：`kimi acp`）
- `minimax`（MiniMax Code：`mcode acp`）

ACP 后端通过 JSON-RPC 2.0 over stdio 通信，自动完成 `initialize`、`session/new` / `session/resume` / `session/load`、模型/深度协商与 `session/prompt`。

---

## 三、注册自定义成员与独立环境变量文件

可以通过 `member` 子命令接入任何未预置的 ACP 工具，或者把同一款 CLI（如 Claude Code / OpenCode）通过独立 `--env-file` 接到不同的模型供应商，**配置文件不保存任何密钥**：

```text
# 接入自定义 ACP Agent
python3 "<skill-dir>/scripts/maestro.py" member my-agent acp -- /path/to/my-agent --acp

# 为已有 CLI 绑定独立的模型与环境变量文件（仅保存文件路径，建议 chmod 600）
python3 "<skill-dir>/scripts/maestro.py" member claude-glm claude -- claude --env-file ~/.config/maestro/glm.env
```

`env-file` 格式为标准 `KEY=VALUE`（支持 `#` 注释与可选 `export ` 前缀）。

---

## 四、无 Python 环境的降级手工命令

当目标机器无 Python 3.9+ 时，须先告知用户自动化指纹与冷却护栏不可用，经确认后可按以下原生命令手工调用（结束后务必手工执行 `git status` 与 `git diff`）：

- **Codex 只读**：`codex exec --skip-git-repo-check -c sandbox_mode="read-only" -`
- **Claude 只读**：`claude -p --permission-mode plan --allowedTools Read,Glob,Grep`
- **OpenCode 只读**：`opencode run --agent plan --model <provider/model>`
- **Pi 只读**：`pi --mode json --no-approve --tools read,grep,find,ls`
- **Antigravity**：`agy -p "<任务>" --output-format json`
