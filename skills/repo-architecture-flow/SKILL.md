---
name: repo-architecture-flow
description: 依据代码或方案绘制、更新项目分层、调用链及双方案对比图，输出 SVG 和可编辑 Draw.io，支持工程与手绘风。纯部署拓扑仅在用户明确要求时使用。
---

# Repo Architecture Flow

将代码仓库或技术方案转化为**真实有据、自上而下、原生可编辑**的流程架构图。每次交付必须同时生成并保持完全一致的两份文件：

- `docs/architecture/<project>-flow-architecture.svg`：用于直接预览、文档/推文展示与 Confluence 页面插入（用户指定路径时从其指定）。
- `docs/architecture/<project>-flow-architecture.drawio`：原生 mxGraph XML 源文件，供 diagrams.net 或 Confluence draw.io 宏继续编辑。

仅当用户额外要求时才附加生成 HTML 预览页；HTML 不可替代 `.drawio` 源文件。

---

## 跨平台命令准则

- 不要假设运行环境一定是 `bash`（Windows 默认常为 PowerShell）。避免在通用步骤中依赖 heredoc、`2>/dev/null`、`$(...)` 或 Linux 专属路径展开。
- 优先使用本技能自带的纯 Python 标准库脚本采集事实与校验产物（Windows / macOS / Linux 通用）。
- 搜索文件优先用 `rg --files`；不可用时在 PowerShell 用 `Get-ChildItem -Recurse` / `Select-String`，在 bash/zsh 用 `find` / `grep`。

---

## 工作流程

### 1. 采集架构证据

1. **单仓库 / 双仓库代码扫描**：浏览顶层目录、构建文件、`AGENTS.md` / `CLAUDE.md` / `README.md`，并对每个本地目标仓库运行[事实采集脚本](scripts/collect_architecture_facts.py)（自动识别多语言入口、消费者、定时任务/状态图、核心服务、出站客户端、存储适配并脱敏配置）：
   ```text
   python "<skill-dir>/scripts/collect_architecture_facts.py" --root "<repo-root>" --json
   ```
   `syntax`、`name`、`config` 分别是语法匹配、命名线索和配置线索。检查跳过及截断统计，按需限定 `--source-root` / `--resources-root` 或提高 `--max-items`。逐条沿源码核对真实调用和方向，未证实的关系标为待确认或省略。不要把敏感配置写入产物。
2. **方案/竞品对比场景（无单一本地仓库时）**：若用户提供的是两套框架/方案资料、设计文档或参考图做 `A vs B` 架构对比，基于已核实的源码、官方文档或用户输入提炼双边核心链路与差异维度，不凭空编造未证实的组件。

### 2. 检查存量架构图（增量优先）

- 若已有 `.drawio`，优先沿用其整体层级、配色与模块命名习惯做增量修订（除非旧图方向混乱或用户要求切换主题/重绘）。
- 若仅有 `.svg` 或参考图片，理解其结构语义与视觉风格需求后重新构建原生可编辑 `mxCell` 节点。

### 3. 选择「语义图型」与「视觉主题」

1. **选择唯一语义图型**（阅读 [`references/diagram-archetypes.md`](references/diagram-archetypes.md) 获取对应分层细则）：
   - **服务分层型**（完整后端 / DDD / 业务平台）
   - **代码逻辑分层型**（Python/FastAPI/Triton / 模型推理 / 算法引擎）
   - **中间件处理链路型**（网关 / 协议适配 / 数据组装与路由中心）
   - **业务泳道型**（端到端业务流 / 页面生成 / 训练标注评测闭环）
   - **组件/包逻辑型**（Maven/Gradle 多模块 / `provider-core-common` / 分词索引 SDK）
   - **双流程/状态机型**（单服务内同步检索链路 + 异步/Agent 状态机双主线并存）
   - **架构/方案对比型（A vs B）**（两套框架、竞品或重构前后方案并列对比：顶层公共入口 → 左右双容器「左调用栈 + 右侧特点栏」→ 底部核心差异维度卡片）
2. **选择视觉主题**（详见 [`references/drawio-svg-spec.md`](references/drawio-svg-spec.md)「双视觉主题配置细则」）：
   - **工程标准风（默认）**：规整圆角框、直角正交线（`rounded=0`）、克制企业配色，适合研发设计文档与 Confluence 归档。
   - **手绘科普风（Sketch / Excalidraw 风格，按需启用）**：当用户提及“手绘风 / Excalidraw 风 / 白板风 / 技术科普 / 推文配图 / 参考手绘图风格”，或在做 `A vs B` 方案对比信息图且希望视觉生动时启用——采用纸感暖白底、马卡龙柔和色块、马克笔高亮标题色带、圆角正交分叉线（`rounded=1`）、draw.io 原生 `sketch=1` 手绘描边以及节点内嵌代码胶囊（如 `delegate_task()`）。
3. **高信噪比提炼原则**：
   - 所有图型主阅读方向统一**自上而下**，禁止左进右出或中心发散主干。
   - 单系统工程图中，每个核心业务域（控制在 3–5 个）展示中文名、一句职责、**1–3 个核心类名/文件线索**与 2–4 个关键能力点；对比图中聚焦双边核心机制、代表原语/接口胶囊与底部差异对照，不堆砌全量目录或统计数字。
   - 默认过滤 Docker、K8s、JVM、CI/CD、端口号等部署噪音（除非项目本身即运维/调度平台或用户明确指定）。

### 4. 生成 `.drawio` 与 `.svg`

复用同一组节点、标签、布局、边及端点数据生成两个文件，按规范写入 SVG 对照属性。遵循 [`references/drawio-svg-spec.md`](references/drawio-svg-spec.md) 生成两份结构与文案完全一致的文件：

- **图层顺序固定**：背景层外框与高亮底块 → **所有连接线（edge）** → 标题条/说明文本/模块卡片 → 节点内嵌胶囊徽章（`badge-*`），杜绝线条盖住文字。
- **正交走线**：只允许垂直、水平和 90 度正交折线（手绘风可在折角处用小圆角过渡），走层间空白通道并锚定模块上下外边界；**严禁斜向跨层连线与中心穿字连线**。
- **网格防溢出**：按文本行数与安全间距显式计算容器宽高，正文字号不低于 `10px`。

### 5. 运行脚本自检与修复闭环

生成或修改 `.svg` 与 `.drawio` 后，**必须执行[几何与结构校验脚本](scripts/validate_diagram.py)**：

```text
python "<skill-dir>/scripts/validate_diagram.py" --svg "<svg-path>" --drawio "<drawio-path>" --strict
```

- 检查 XML、编辑性、图层、正交走线、重复 ID、失效端点、重叠和文案容量，以及双产物的标签、节点和有向边。`--strict` 遇到警告也失败。旧图没有对照属性时可先省略该参数诊断，补齐后复检。
- 先修复结构与内容，再精简文案、扩大卡片或调整路线，重跑校验。穿卡与文本容量是估算，自动路由和实际字形仍需视觉复核。无法排除警告时说明具体原因，分别报告脚本结果与渲染检查状态，不宣称未执行的检查通过。
- **无 Python / 脚本不可用兜底**：采集阶段改用 `rg --files`（或 PowerShell `Get-ChildItem` / `Select-String`、bash `find` / `grep`）手动核对入口、核心服务与存储配置；校验阶段逐项人工核查 XML 闭合、Z-Order、正交走线、双产物文案与有向边一致性，并在交付中明确说明未执行脚本校验。

---

## Confluence 上传说明

本技能只生成本地 `.drawio` 与 `.svg` 文件，不自动调用 Confluence API 发布页面。交付时可按需指引参考 [`references/confluence-upload.md`](references/confluence-upload.md)。
