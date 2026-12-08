# 评价规则：判断边界、证据、偏倚四态与分级

本文件定义 `scripts/appraisal.py` 与 `references/rubrics.json` 实际执行的规则。规则与脚本不一致时以脚本为准并修复文档。

## 1. 文本模式

- `fulltext`：输入提供分节文本或全文。所有维度可判。
- `abstract_only`：仅有摘要。量表中 `fulltext_required=true` 的维度强制 `not_assessable`；其余维度可用摘要证据判断。结果必须记录范围限制。
- `empty`：无任何可读文本。所有维度 `not_assessable`、所有偏倚领域 `insufficient`，等级 `insufficient_evidence`。

## 2. 判断边界（judgment）

| 判断 | 含义 | 证据要求 |
|---|---|---|
| supported | 原文证据支持该检查点达标 | ≥1 条逐字证据 |
| concern | 原文证据显示具体问题 | ≥1 条逐字证据指出问题所在 |
| not_reported | 应报告的内容在可得文本中未报告 | ≥1 条逐字证据锚定相关章节（如仅列出结局而无测量描述） |
| not_assessable | 可得文本不足以判断 | 可无证据，但必须写 missing_info |

- 证据 = `{section_id, quote}`；quote 在该节文本中空白折叠后逐字出现。章节指针必须真实存在。
- 每条判断写理由与 0–1 置信度；置信度越界拒绝。
- not_reported 与 not_assessable 的区别：前者是"原文该报没报"（报告完整性问题），后者是"我拿到的文本不够判"（证据可得性问题）。

## 3. 偏倚领域四态（state）

- `definite`：原文明确显示该偏倚存在（如未隐藏分配）。
- `probable`：原文迹象强烈提示但未确证（如 harms 未系统收集提示选择性报告）。
- `no_sign`：原文证据显示该环节有防护（如描述 concealment）。
- `insufficient`：可得文本不足以判断；必须写理由。
- 前三态必须附逐字证据；空文本模式只允许 insufficient。

## 4. 分级阈值（推导，不可手写）

按顺序：

1. 全部维度 not_assessable → `insufficient_evidence`。
2. 任一 `critical=true` 维度 judgment=concern → `high`。
3. 任一维度 concern，或任一关键维度 not_reported → `moderate`。
4. 其余 → `low`。

`low` 只表示"在可判范围内未发现问题"，不等于全文质量可靠；摘要/空文本模式的范围限制必须同时呈现。关键 concern 清单随等级输出。

## 5. 研究类型与量表

- 案例声明 study_type 时必须一致；未声明时必须附原文设计证据（study_type_evidence）确定类型。
- 量表（rubrics.json v1.0.0）：randomized_trial 7 维 5 域；observational_cohort 7 维 5 域；systematic_review 7 维 5 域；methods_paper 7 维 3 域。维度与领域必须全量覆盖，不得增删。
- 任务自带量表时以任务为准；本量表是默认值。

## 6. 人工复核入口

`review_flags`：`{target_id, issue, suggested_action}`，target 必须是已知维度/领域。分歧与改动应沉淀为量表或判据的修订（更新 rubrics.json 版本并重跑回归），而不是一次性修补输出。

## 7. 确定性

维度按 dimension_id、领域按 domain_id 排序；不确定性按固定顺序生成；相同输入重复运行字节一致；`check` 全量重算比对。
