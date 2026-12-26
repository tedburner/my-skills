# AGENTS.md

本文件为当前自定义技能仓库（支持 Claude Code / Codex / Antigravity，`CLAUDE.md` 通过 `@AGENTS.md` 共享本文件）的维护指南。

---

## 仓库概述

这是一个 **个人 Agent Skills 仓库**，用于集中编写、演进和备份可复用的自定义技能（Skills）。每个技能均可通过 `/技能名` 显式调用，也可根据 `SKILL.md` frontmatter 的 `description` 按语义触发。

---

## 技能结构与编写约定

### 目录规范

```text
skills/<技能名>/
├── SKILL.md           # 技能触发条件、核心原则与主流程（必需，建议控制在 300 行内）
├── references/        # 按需加载的细分规范、模板与映射表（可选）
│   └── *.md
├── scripts/           # 跨平台确定性采集或校验脚本，优先使用 Python 标准库（可选）
│   └── *.py
└── agents/            # 特定客户端扩展元数据，如 Codex 的 openai.yaml（可选）
    └── openai.yaml
```

### 质量准则

1. **Skill / Rule / Script 三层分层**：需要上下文判断、多轮追问或适应性工作流放 `skills/`；跨技能常驻红线放 `rules/`；相同输入必得相同结果的扫描、校验与元数据生成放 `scripts/`（仅依赖 Python 3.9+ 标准库）。
2. **渐进式披露与逐句裁剪**：`SKILL.md` 只放每次执行都必需的流程与红线（建议控制在 300 行内）；多分支图型、大段模板或长映射表下沉到 `references/` 并写明读取时机。新增规则优先合并进已有条目，避免同义堆砌；不写无法改变模型默认行为的空洞说教。
3. **禁止无标签纯文本回复模板**：`SKILL.md` 中描述聊天输出字段时使用普通 Markdown 列表，避免使用无语言标签的围栏代码块（防止模型逐字照抄输出等宽回执）；可执行代码/命令块须带明确语言标签（`validate_skills.py` 强制检查）。
4. **确定性检查脚本化与优雅兜底**：重复性的仓库扫描、XML/坐标重叠检测、格式校验、截断摘要与进度同步优先封装到 `scripts/`，同时在 `SKILL.md` 明确无 Python / 缺依赖时的降级兜底路径，兜底时不得跳过安全门禁，且须如实说明未运行脚本校验。
5. **跨平台 Shell 与客户端兼容**：命令示例须兼容 Windows PowerShell 与 macOS/Linux bash/zsh（例如 Git `@{u}` 必须加引号写作 `"@{u}"`，不在通用命令中硬编码 `2>/dev/null || true` 或 bash heredoc）。多客户端能力映射统一记录在 `docs/harness/README.md`；凡在 frontmatter 声明 `disable-model-invocation: true` 的技能，必须在 `agents/openai.yaml` 同步声明 `allow_implicit_invocation: false`。
6. **安全与授权边界**：涉及 Git 提交/推送、外部发布的技能必须保留敏感信息扫描与显式确认门禁，并兼容用户更高优先级的全局安全规则。

### 单一事实源与生成产物

- `VERSION` 是全仓库唯一版本号来源，`SKILL.md` frontmatter 不得声明 `version`。
- `.claude-plugin/marketplace.json`、`.agents/plugins/marketplace.json`、`.codex-plugin/plugin.json` 与根目录 `plugin.json` 均为生成产物，禁止手改；修改 `VERSION` 或 `SKILL.md` frontmatter 后运行 `python3 -B scripts/build_metadata.py`（或 `make regenerate`）重新生成。
- `skills/RESOLVER.md` 维护全部技能的路由、消歧与串联关系，与 `README.md`、`AGENTS.md` 技能表共同接受 `scripts/validate_skills.py` 校验。
- `packaging.allowlist` 为默认拒绝的发布白名单，由 `scripts/package_skills.py` 校验并打包。

---

## 当前技能

| 技能名称 | 命令 | 说明 |
|----------|------|------|
| <img src="docs/logo/git-commit.png" width="28" height="28" align="center" alt=""> Git Commit 生成器 | `/git-commit` | 汇总差异、冲突与脱敏风险位置，按 Gitmoji、Jira 或仓库规范拟稿，支持单号推断、四选一确认和独立推送 |
| <img src="docs/logo/repo-architecture-flow.png" width="28" height="28" align="center" alt=""> Repo 架构图生成器 | `/repo-architecture-flow` | 单次扫描收集多语言证据，支持 7 类图型和双主题，校验 SVG 与可编辑 Draw.io 的布局、标签和有向边 |
| <img src="docs/logo/tech-graph.png" width="28" height="28" align="center" alt=""> Tech Graph 技术图谱生成器 | `/tech-graph` | 将技术文章、工具清单和选型资料绘制成信息图，支持 7 种布局、3 种主题，输出 SVG 与高清 PNG |
| <img src="docs/logo/shipyard.png" width="28" height="28" align="center" alt=""> Shipyard 技术方案流程 | `/shipyard` | 独立方案按轻量设计或 HLD/LLD 分阶段实施，区分本地与外部验收，支持进度、回链校验及跨会话恢复和归档 |
| <img src="docs/logo/s3-upload.png" width="28" height="28" align="center" alt=""> S3 文件上传 | `/s3-upload` | 预览并核对 COS、OSS、S3 或 R2 上传计划，检查敏感文件和覆盖风险，生成 Markdown 链接并按授权删除单个对象 |
| <img src="docs/logo/article-translate.png" width="28" height="28" align="center" alt=""> 文章精译工作流 | `/article-translate` | 定调初稿、四维审校与精稿校验，支持长文分块续译、术语一致性检查、超长文按文件交付与临时目录清理 |
| <img src="docs/logo/minesweeper.png" width="28" height="28" align="center" alt=""> Minesweeper 项目扫雷器 | `/minesweeper` | 只读评估交付风险，支持快速、全量、差异、专项审查和历史复核，按证据分级并给出整改建议 |
| <img src="docs/logo/janitor.png" width="28" height="28" align="center" alt=""> Janitor 项目清道夫 | `/janitor` | 开发与交接收尾，清理代码残留与局部技术债，同步文档和项目规则，支持跨目录盘点、记忆整理、只读审计与授权清场 |
| <img src="docs/logo/maestro.png" width="28" height="28" align="center" alt=""> Maestro 指挥家 | `/maestro` | 跨平台编排多模型 CLI 协作与编码派活，内置 5 大原生后端与 ACP 协议，支持场景会诊、Lanes 路由与主控验收 |

---

## 开发规范

### 技能 Logo

在 `docs/logo/` 按技能目录名保存 SVG 源图和 512 × 512 的 PNG，两个技能列表均引用 28 × 28 的 PNG。保留圆角外的透明区域。

使用 96 × 96 画布、半径 23 的深蓝色底（`#132039`），主体约占画布的 70%～76%。以一种主题色搭配白色（`#F5FAFF`），必要时少量点缀。常规描边 7～8，复杂图形可降至 5.5～6.5。文字转路径，在浅色和深色背景下检查 28px 的辨识度。

### 新增或更新技能后

1. **必须同步更新 `README.md`、`AGENTS.md` 中的技能列表表格与 `skills/RESOLVER.md` 路由表**，保持三处一致。
2. 修改 `VERSION` 或 `SKILL.md` frontmatter 后，必须运行 `python3 -B scripts/build_metadata.py` 同步更新多端 Plugin 清单。
3. 核对技能内部所有相对 Markdown 链接（`references/*.md`、`scripts/*.py`）均指向真实存在的文件，无断链或过期引用。
4. 交付前运行 `make test`（或依次执行 `validate_skills.py`、`build_metadata.py --check`、`package_skills.py --check` 与 `unittest` 回归）。
