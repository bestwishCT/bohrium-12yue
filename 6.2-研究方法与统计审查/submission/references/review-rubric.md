# 审查清单、缺陷性质与严重度锚点（研究方法与统计审查）

## 五个检查面（facet）

| facet | 必查内容 |
|---|---|
| `research_design` | 设计类型与研究问题匹配；对照、分组、盲法与偏倚控制；主要终点与假设是否事先明确 |
| `variable_definition` | 暴露/结局/协变量定义、测量与编码一致；切点、单位换算、缺失值处理有依据；变量类型与模型匹配 |
| `statistical_methods` | 检验方法与数据结构、分布假设、样本独立性匹配；多重比较、重复测量、交互项、敏感性分析处理 |
| `sample_size_power` | 估算依据、效应量来源、α 与把握度报告且合理；实际入组与估算差异、失访与剔除处理 |
| `results_reporting` | 效应量与置信区间、精确 p 值、统计量与自由度；图表与正文数值一致；报告规范符合度 |

每个面必须有覆盖记录：`checked` + `note` 或 `finding_ids`。无法检查写 `checked: false` + 原因，最终状态不得 complete。

## 缺陷性质（defect_nature）与判定（verdict）

| defect_nature | 含义 | 允许 verdict |
|---|---|---|
| `misuse` | 做错了：方法与数据结构不匹配、相关当因果、p 值误读 | `error`（或 `convention_issue`） |
| `not_reported` | 没报告：缺估算依据、缺校正说明、缺效应量 | 只能 `insufficient_evidence` 或 `convention_issue`，禁止 `error` |
| `inconsistent` | 前后矛盾：跨章节数值、显著性表述冲突 | `error` |
| `design_gap` | 设计缺口：缺少对照、终点未事先明确 | `error` 或 `insufficient_evidence` |

状态：`issue`（确认问题）/ `needs_recheck`（待复核，必须 `missing_info`）/ `pass`（未发现问题，verdict none、severity info）。

## 严重度锚点（severity）

| 级别 | 锚点 |
|---|---|
| `critical` | 动摇主结论：主终点统计口径错误、相关当因果支撑核心论点。必须写 `severity_basis` |
| `major` | 影响重要结论或可复现性：多重比较未校正、样本量矛盾、关键 p 值误读 |
| `minor` | 局部问题：次要结局报告不全、非关键数值不一致 |
| `info` | 提示与建议 |

严重度与缺陷性质相称，不得一律"重大缺陷"。

## 红旗 lint 处置规则

| kind | 确认时 finding 引文必须包含 |
|---|---|
| `correlation_causation` | 相关或因果表述句 |
| `observational_causal_claim` | 因果表述句 |
| `p_significance_mismatch` / `p_nonsignificant_as_proof` / `p_probability_misread` | 含 p 值的那句话 |
| `multiple_comparisons_uncorrected` | 多重比较表述句 |
| `sample_size_justification_missing` | 样本量表述句 |
| `numeric_inconsistency` | 含矛盾数值的原文 |

处置：`confirmed`（确认，必须关联 issue；报告缺失类可关联 needs_recheck）/ `dismissed`（不成立，必须写理由，如分组 n≠总 N、转述他人结论、明示假设情形）/ `needs_recheck`（材料不足，写缺什么）。lint 是线索不是结论；把可接受做法判成硬伤与漏掉硬伤同样错误。

## 定位与修改建议

locator 用 `章节ID#sentN`，材料有页/段/表号时补充。建议必须可执行：改哪一句、补什么证据、把哪个结论强度降下来；"建议补充样本量说明"这类空话不合格，应写明补估算依据的哪些要素。
