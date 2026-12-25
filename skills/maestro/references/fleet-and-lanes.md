# 工作通道（Lanes）配置与路由规范

**Lane（工作通道）**把不同类型的编码任务（如 `feature`、`tests`、`ui`、`refactor`、`complex`）映射到指定的外部 CLI 成员及参数（模型、深度/variant、超时、是否只读），避免每次派活重复指定参数，并把耗 token 的机械工作分流到合适的订阅或工具上。

---

## 一、配置作用域与优先级

| 优先级 | 作用域 | 路径 | 说明 |
|---|---|---|---|
| 1（最高） | 项目级（`project`） | `<git-root>/.maestro/config.json` | 仅放 `lanes`，不允许 `agents`；整条 Lane 覆盖全局；受本地 SHA-256 信任哈希保护 |
| 2 | 全局席位覆盖（`global:<agent>`） | `~/.config/maestro/config.json` 的 `agents.<identity>.lanes` | 当你在多个主控客户端（如 Claude Code、Cursor、Antigravity）间切换时，可按席位差异化覆盖 |
| 3 | 全局共享（`global`） | `~/.config/maestro/config.json` 的 `lanes` | 默认所有席位共享 |

> **信任门禁（Fail Closed）**：项目目录中的 `.maestro/config.json` 若来自外部克隆或被手工编辑，其内容哈希会与 `<git-dir>/maestro/project-config.sha256` 不匹配，脚本会直接拒绝调度，直到你审阅文件、经用户确认后执行：
> `python3 "<skill-dir>/scripts/maestro.py" lane approve --cwd <仓库目录>`

---

## 二、引导用户配置 Lanes 的推荐流程

当用户要求“帮我配一套派活通道 / Lanes”时，按以下 4 步推进，**未经用户明确同意不得写入配置**：

1. **发现与可选用量扫描**：
   - 运行 `maestro.py setup` 确认本机已安装成员。
   - 若用户同意扫描本地活跃度（仅统计各 CLI 会话目录的文件数和最近修改日期，**绝不读取对话内容**），运行 `maestro.py setup --usage`。
2. **明确分配策略（一次问清，不要连环盘问）**：
   - **保护与分流**：哪些订阅额度需要省着用？哪些 CLI 适合承担有明确测试门禁的常规任务（如补测试、机械重构）？
   - **高风险任务**：安全、并发、数据迁移、架构方案等高风险通道交给哪个最强模型？
   - **作用域**：写入 `global`（所有仓库生效）还是 `project`（仅当前仓库）？
3. **展示提案表格并等待确认**：
   - 推荐保留 **3～5 条**常用 Lane，每条标明 `member`、`model`、`effort/variant`、`timeout` 及选择依据（用户指定 / 用量数据 / 建议默认值）。
   - 未经用户回答的参数直接省略，让目标 CLI 使用其自身默认配置（OpenCode 新会话除外，必须由用户确认 `provider/model`）。
4. **批准后写入并核验**：
   ```text
   python3 "<skill-dir>/scripts/maestro.py" lane set feature --member codex --effort high --scope global
   python3 "<skill-dir>/scripts/maestro.py" lane set tests --member opencode --model <provider/model> --variant medium --scope global
   python3 "<skill-dir>/scripts/maestro.py" lane list --cwd .
   ```

---

## 三、按主控席位调度（Per-Orchestrator）

若全局配置中为某条 Lane 设置了 `agents.<席位>` 覆盖：
- 调度该 Lane 时必须显式传入 `--agent <席位>` 或设置环境变量 `MAESTRO_ORCHESTRATOR=<席位>`；
- 若故意使用共享全局 Lane，设为 `MAESTRO_ORCHESTRATOR=__shared__`；
- 传入未配置的席位名或漏传席位时，脚本会直接报错失败（fail closed），防止静默路由到错误后端。

---

## 四、通道参数校验规则

- `member`：必填，必须是已登记的成员名。
- `model` / `variant` / `provider`：仅允许安全标识符字符（字母、数字及 `._:@~/#-`）。
- `effort`：`none` / `low` / `medium` / `high` / `xhigh` / `max`（OpenCode 推荐使用 `variant`）。
- `timeout`：支持 `30m`、`2h`、`90s` 等时长格式。
- `read_only`：设为 `true` 时，即使在 `work` 场景调用该 Lane 也会强制降级为只读模式并触发目录指纹校验。
