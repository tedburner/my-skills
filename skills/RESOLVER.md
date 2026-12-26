# Skills Resolver — 路由、消歧与串联指南

本文件为 `my-skills` 仓库 9 个技能的统一路由与消歧索引，由 `scripts/validate_skills.py` 校验覆盖一致性。新增、更名或调整技能边界时须同步更新本表。

---

## 快速路由表

| 技能 | 命令 | 典型触发场景 | 明确排除（Not for） |
|---|---|---|---|
| `shipyard` | `/shipyard` | 独立方案落盘、HLD/LLD 设计、工单拆解、跨会话恢复与归档 | 沿用现有 OpenSpec 变更、口头讨论或无需文档的小改动 |
| `maestro` | `/maestro` | 跨平台调用多模型独立出方案/挑刺/审改动/对抗跑证，或派给外部 CLI 实现并验收 | 极小改动可直接完成，或用户要求当前助手亲自编写 |
| `minesweeper` | `/minesweeper` | 上线前只读排雷、变更风险评估、专项审查、已有告警分诊与历史复核 | 单个已发生故障调试、过期注释清理、直接改代码 |
| `janitor` | `/janitor` | 开发/重构后跨目录盘点与扫尾、清残留/过期注释/死代码、同步文档与规则、整理记忆 | 常规功能开发调试、纯文稿润色、磁盘清理 |
| `git-commit` | `/git-commit` | 提交代码、提交推送、脱敏定位风险、兼容旧称 git-commit-jira、按 Gitmoji/Jira/仓库规范拟稿、确认提交或推送 | 只读历史/差异查询、单纯解决合并冲突 |
| `repo-architecture-flow` | `/repo-architecture-flow` | 扫描真实代码仓库，生成工程/手绘风架构图与对比图（SVG + Draw.io） | 纯文章/清单类信息图（无代码仓库证据） |
| `tech-graph` | `/tech-graph` | 将技术文章、工具清单、选型资料绘制成信息图（SVG + PNG） | 从代码仓库提取真实架构拓扑 |
| `article-translate` | `/article-translate` | 技术文章、文档、论文、博客、Newsletter 的三步精译、长文续译或译文润色 | 单个词义查询或语法答疑 |
| `s3-upload` | `/s3-upload` | 预览并上传博客图片/附件到 COS/OSS/S3/R2、生成 Markdown 链接、删单对象 | 仅编辑本地文章或移除本地引用（不操作云端） |

---

## 高频冲突消歧

| 容易混淆的组合 | 决策准则 |
|---|---|
| `/minesweeper` vs `/janitor` | **评估能否交付（只读排雷、给风险分级与反证）**用 `/minesweeper`；**开发完成后清理残留、同步过期文档与规则（可授权写入）**用 `/janitor`。 |
| `/minesweeper` vs `/maestro`（`review` / `challenge`） | 由当前模型单兵做只读交付排雷用 `/minesweeper`；需要**外部模型独立视角**或**多模型并行跑证挑刺**用 `/maestro`。 |
| `/shipyard` vs `/maestro`（`plan` / `check`） | 需要把方案落盘为 `design.md` / `hld.md` / `tasks.md` 并跨会话跟踪用 `/shipyard`；需要让外部模型独立构思或对已有方案挑刺用 `/maestro`。两者常串联使用。 |
| `/repo-architecture-flow` vs `/tech-graph` | 证据来自**真实代码库**（模块、调用链、数据流）且需要可编辑 Draw.io 用 `/repo-architecture-flow`；素材来自**文章/清单/选型笔记**做知识卡片/信息图用 `/tech-graph`。 |
| `/janitor` vs `/git-commit` | 先用 `/janitor` 清代码残留、对文档和规则；确认工作树干净可控后，再用 `/git-commit` 拟稿、核查敏感风险并提交。 |

---

## 典型研发交付串联链路

1. **中大型需求完整闭环**：`/shipyard`（设计落盘与拆单）→ `/maestro`（按需多模型方案挑刺或派活实现）→ `/minesweeper`（只读交付排雷）→ `/janitor`（收尾清理与文档同步）→ `/git-commit`（规范提交与按需推送）。
2. **已有改动快速把关**：`/minesweeper`（快速排雷）→ `/janitor`（清理残留）→ `/git-commit`（提交）。
3. **技术写作与发布**：`/article-translate`（精译/润色）+ `/tech-graph` 或 `/repo-architecture-flow`（配图）→ `/s3-upload`（上传图床生成链接）。
