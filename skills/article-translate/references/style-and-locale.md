# 文体定调与地区用语速查

本文件在需要确认文体策略、地区变体或小语种处理方式时按需读取。

---

## 1. 文体与受众（`style`）

未显式指定时，根据原文体裁自动推断：

| `style` | 适用文章类型 | 翻译策略 | 段落约束 |
| --- | --- | --- | --- |
| `technical`（默认） | 技术博客、API/架构文档、工程教程、Release Notes | 准确克制、逻辑清晰；代码标识符/API/CLI/产品名保留原文；去英文从句嵌套 | 严格 1:1 对应 |
| `academic` | 论文、研究报告、白皮书、综述 | 客观严谨、术语严格对齐学界通用译名；避免口语化与主观修饰 | 严格 1:1 对应 |
| `editorial` | 专栏评论、深度特稿、Newsletter、公众号长文 | 兼顾忠实与阅读节奏；允许拆解超长英语句，善用中文短句与自然过渡 | 保留章节与信息完整，允许句群微调 |
| `marketing` | 产品发布、Landing Page、品牌故事 | 突出卖点与语气张力；允许意译标语与修辞，贴合目标市场表达 | 保留模块结构，按传播效果调整节奏 |

---

## 2. `source_lang` / `target_lang` 命名约定

统一使用英文全称（首字母大写）：`Chinese`、`English`、`Japanese`、`Korean`、`French`、`German`、`Spanish`、`Portuguese`、`Russian`、`Arabic`、`Vietnamese`、`Thai`、`Indonesian`、`Italian`。

---

## 3. 地区变体（`country`）

仅在用户明确指定或上下文强烈暗示时设置，避免误用地区口吻。

### 中文

| `country` | 风格特点 |
| --- | --- |
| `China` 或留空 | 简体中文、大陆通用译法（软件、网络、打印机、项目、默认） |
| `Taiwan` | 繁体中文、台湾惯用词（軟體、網路、印表機、專案、預設、資訊） |
| `Hong Kong` | 繁体中文、港式书面/惯用词（軟件、網絡、打印機、項目、預設） |
| `Singapore` | 简体中文、新加坡华语习惯，适当保留英文专有名词 |

### 英文

| `country` | 风格特点 |
| --- | --- |
| `USA` 或留空 | 美式拼写（color、organize、center）与美式表达 |
| `UK` | 英式拼写（colour、organise、centre）与英式表达（lift、autumn、queue） |
| `Australia` | 接近英式拼写，澳洲日常表达 |
| `Canada` | 拼写偏英式，用词偏美式 |

### 西班牙语 / 葡萄牙语 / 法语

| 语种 | 常见 `country` 与核心差异 |
| --- | --- |
| 西班牙语 | `Spain`（*vosotros*、*ordenador*） vs `Mexico` / 拉美（*ustedes*、*computadora*） vs `Argentina`（*vos*） |
| 葡萄牙语 | `Brazil`（*você*、动名词进行时） vs `Portugal`（*tu*、欧洲葡语词汇） |
| 法语 | `France`（本土法语） vs `Canada`（魁北克法语，技术词倾向法语化） |

---

## 4. 小语种与低资源语种

对于训练语料较少的语种（部分非洲语言、少数民族语言、古典语言）：
- 优先要求用户提供 1–2 段领域参考译文或核心术语表。
- 仍执行三步流程，但在交付时固定补充一句：「建议请母语者复核」。
