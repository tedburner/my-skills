# Personal Skills

个人 Agent Skills 仓库（适用于 Claude Code / Codex / Antigravity），用于统一存储、维护和备份自定义技能配置。

## 技能列表

| 技能名称 | 命令 | 说明 |
|----------|------|------|
| Git Commit 生成器 | `/git-commit` | 只读检查暂存范围、冲突与敏感风险，生成 Gitmoji 或仓库规范说明，支持四选一确认和独立推送 |
| Git Commit（Jira）生成器 | `/git-commit-jira` | 按分支与历史区分单号候选，结合改动推断类型，独立检查提交范围、确认与远端分歧 |
| Repo 架构图生成器 | `/repo-architecture-flow` | 单次扫描收集多语言证据，支持 7 类图型和双主题，校验 SVG 与可编辑 Draw.io 的布局、标签和有向边 |
| Shipyard 技术方案流程 | `/shipyard` | 轻量设计或 HLD/LLD 分阶段实施，区分本地与外部验收，支持进度、回链校验及跨会话恢复和归档 |
| S3 文件上传 | `/s3-upload` | 预览并核对 COS、OSS、S3 或 R2 上传计划，检查敏感文件和覆盖风险，生成 Markdown 链接并按授权删除单个对象 |

---

## 本地检查

在仓库根目录使用 Python 3.9+ 和 Git。按环境将 `python` 换成 `python3` 或 `py -3`。每个技能可单独安装，两种 Git 技能各自包含完整检查逻辑。

```text
python -B scripts/validate_skills.py
python -B -m unittest discover -s tests
```

第一条命令检查入口字段、客户端元数据、链接、脚本语法及两份技能表。第二条使用临时仓库、示例文档、图形和模拟存储客户端做离线回归。检查只需标准库，实际云端操作另需安装 [S3 依赖](skills/s3-upload/requirements.txt)。

## 备份说明

本仓库作为个人 Skills 的唯一维护源与备份存储。
