# 输出契约七件套

| 文件 | 内容 | 关联 |
|---|---|---|
| terms.json | 收录术语数组：id/zh/en/subfield/definition/usage_boundary/aliases/evidence_ids/status | evidence_ids → evidence.json |
| pending.json | 待补证数组：id/zh/en/reason/status/evidence_ids | status ∈ missing/unread/access_failed/concept_mismatch |
| sources.json | 来源数组：id/title/card/access/locator_type/version | evidence.source_id → sources.id |
| evidence.json | 证据数组：id/source_id/quote/locator/kind/read_scope | quote 逐字在来源卡 |
| changes.json | 变更数组：id/type/term_id/before/after/merge_to/justification/evidence_ids | 维护案例必填，建表可为空数组 |
| run-log.json | 步骤、网络使用（false）、工具、实际数量、目标差距、未完成部分 | 由 assemble 生成 |
| summary.md | 领域、数量、待补证清单、限制 | 由 assemble 生成 |

## 关联完整性

- 每个 term.evidence_ids 中的 ID 必须存在于 evidence.json。
- 每条 evidence.source_id 必须存在于 sources.json；provided 来源必须有可读卡路径。
- 来源卡与 sources.json 是同一材料的阅读版与结构化版，不重复计数。
- changes.merge_to 必须指向新表中的术语；revise.before 必须与旧表逐字段一致。

## 状态口径

- collected 表示整理者收录；评审状态单独记录。
- 结构检查（脚本）只证明可定位事实；学术核验（概念对应）由整理者判断并留证据。
