# 主张类型、逻辑缺陷与严重度判据（论文逻辑与论证审查）

## 主张类型（kind）

| kind | 识别 | 处理 |
|---|---|---|
| `author_claim` | 作者自己的断言（表明/因此/综上/导致…） | 逐条核查证据支持；unsupported/partially_supported 必须关联问题 finding |
| `cited_opinion` | 转述他人观点（有研究认为/et al/[n]…） | 不是作者主张；原文可得时核对转述忠实性，不可得标 cannot_determine |
| `hypothesis` | 明示假设/预期情形（假设/假说/理论上…） | 按假设处理，可 not_applicable；不得报成作者自相矛盾 |

类型提示由脚本给出，Agent 必须按上下文确认或更正。把转述/假设报成作者缺陷，必须先写 `attribution_check` 说明为何仍成立（如作者 endorse 并用作自身论证前提）。

## 支持度（support_level）

- `supported`：本文实验或所引文献证据足以支撑该强度表述，附逐字证据。
- `partially_supported`：证据支持核心但表述加了限定（全称量词、外推、更强因果词），必须关联 finding。
- `unsupported`：证据不存在、方向相反或强度不够，作者主张必须关联 issue/needs_recheck finding。
- `cannot_determine`：证据不可得或歧义，必须 `missing_info`，不断言错误。
- `not_applicable`：仅限 cited_opinion/hypothesis 的合理情形，必须写理由。

## 逻辑缺陷类型（logic_type）

`claim_overstrength` 结论超出数据；`evidence_missing` 关键证据缺失；`reasoning_jump` 推理跳跃/隐含假设未说明；`circular_argument` 循环论证；`hasty_generalization` 以偏概全；`cross_section_inconsistency` 跨章节矛盾（必须双侧逐字证据）；`promise_not_delivered` 引言承诺未交付（确认必须引承诺句+交付章节）；`attribution_error` 归因/转述错误；`other` 其他（basis 写清）。

## 严重度判据（severity + severity_basis）

每条 issue/needs_recheck 必须写 `severity_basis`，回答三问：是否影响主结论？是否可修正？是否影响可复现性？

| 级别 | 锚点 |
|---|---|
| `critical` | 动摇主结论（核心因果结论无证据、主结论与数据相反） |
| `major` | 影响重要结论或论证链完整（承诺未交付、跨章节矛盾、外推过度） |
| `minor` | 局部推理瑕疵，不影响主结论 |
| `info` | 提示与建议 |

不得一律标"中"或一律"重大缺陷"。

## 修改建议

必须可执行：改哪一句（引原句）、补什么证据、把哪个结论强度降下来。空话黑名单（"建议补充论证""建议加强逻辑"等）与过短建议会被脚本拒绝。

## lint 处置

`confirmed`（确认，关联 issue 且引文含触发文本）/ `dismissed`（不成立，写理由：承诺已交付、转述他人因果、明示假设、分组 n≠总 N）/ `needs_recheck`（材料不足，写缺什么）。lint 是线索不是结论。

## 定位与通读

locator 用 `章节ID#sentN`，材料有页/段/图表号时补充；复核人按 locator+quote 直接回到那一句话。每章节写通读记录；未通读（截断/解析失败）如实记录，最终状态不得 complete。
