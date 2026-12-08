# 运行时路径、状态与提交前自查

## 路径

| 用途 | 路径 |
|---|---|
| 原始输入 | `/input/case.json`、`/input/task.md` |
| 中间工作区 | `/app/work/appraisal/`（inventory.json、assessment.template.json、assessment.json、appraisal.json） |
| 最终结果 | `/app/output/result.json`（含 `case_id` 与原 `output_contract` 全部字段） |
| Skill 脚本 | `/skills/weekly-skill/scripts/appraisal.py` |
| 量表 | `/skills/weekly-skill/references/rubrics.json` |

## 状态口径

- `complete`：该研究类型全部维度与偏倚领域有条目，证据校验与分级推导通过。
- 部分完成：如实写明已完成维度与未完成清单；部分结果不得通过 `check` 最终门禁。
- 仅摘要/空文本：可以是 complete，但必须带 document_mode 与范围限制；不得声称评价了全文。

## 提交前自查清单

1. `inventory_verified=true`；章节数、文本、源路径与输入逐条对齐。
2. 研究类型与案例声明一致，或有逐字设计证据。
3. 维度与偏倚领域全量覆盖；每条非弃权判断有逐字证据且章节指针真实。
4. 弃权条目写明 missing_info；摘要模式下全文必需维度全部弃权。
5. 等级与规则推导一致；关键 concern 清单正确。
6. `check` 全量重算通过；契约 Schema、case_id、诚实状态、全量维度/领域 ID 可追溯。
7. 结果 document_mode 与实际一致；范围限制进入不确定性。
8. 重复运行字节一致；没有补造原文、页码、图表、判断或基准分数。
