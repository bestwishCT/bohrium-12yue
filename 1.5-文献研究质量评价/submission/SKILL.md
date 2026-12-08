---
name: evidence-anchored-appraisal
description: Appraise research quality with rubric-driven dimensions, verbatim section-located evidence, four-state bias domains, honest abstention when evidence is insufficient, and a risk grade computed from declared thresholds. Use for 文献研究质量评价、risk-of-bias assessment、study design review、reporting completeness checks、evidence-anchored grading, and tasks that provide /input/case.json plus /input/task.md and require /app/output/result.json.
---

# 文献研究质量评价

## 目标

对给定文献产出"维度—判断—证据—等级"的完整评价表：每条判断锚定原文可定位的逐字片段；维度覆盖与该文献类型应有的检查点匹配；证据不足时显式弃权而不是补齐貌似合理的判断；等级由声明的阈值从维度结果推导。不替代同行评审、事实核验或临床/政策决策。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际文献文本。当前任务指定的文献类型、量表、维度和 `output_contract` 优先于本 Skill 的默认量表。
2. 只引用真实文本中逐字存在的片段（空白折叠后逐字匹配），并标明真实 `section_id`。不得补造原文、页码、图表或判断。
3. 该文献类型的每个量表维度和偏倚领域都必须有条目；证据不足用 `not_assessable` / `insufficient` 显式弃权并写明缺什么。
4. 等级是推导值不是断言：脚本按声明规则计算，手写等级与规则矛盾会被拒绝。
5. `/app/output/result.json` 必须含正确 `case_id` 和原 `output_contract` 全部字段。
6. 中间文件放 `/app/work`，最终结果放 `/app/output`；尽早保存诚实的部分结果。

## 执行流程

### 1. 盘点文献与量表

```bash
python3 /skills/weekly-skill/scripts/appraisal.py extract --case /input/case.json --out /app/work/appraisal
```

脚本仅依赖 Python 3.9+ 标准库，生成：

- `/app/work/appraisal/inventory.json`：文献标题、文本模式（`fulltext` / `abstract_only` / `empty`）、逐节文本与源路径、案例声明的研究类型（若有）、量表版本。
- `/app/work/appraisal/assessment.template.json`：评价表骨架（不是答案）。

量表在 `references/rubrics.json`：四种研究类型（randomized_trial、observational_cohort、systematic_review、methods_paper），每类含维度（是否关键、是否必须全文）与偏倚领域。核对章节数、每节文本与源路径和原始输入一致；定位错误用 `--document-path '$.实际路径'` 重跑。对齐后才把 `inventory_verified` 置 `true`；`appraise` 拒绝未确认盘点。

### 2. 先保存可恢复的部分结果

按 `output_contract` 创建 `/app/output/result.json` 骨架：正确 `case_id`、部分完成状态、已盘点文本模式与"评价表尚未完成"的限制。

### 3. 逐维度填写评价表

阅读 [appraisal-rules.md](references/appraisal-rules.md)。把模板复制为 `/app/work/appraisal/assessment.json`：

- `study_type`：案例已声明则必须一致；未声明则必须附 `study_type_evidence`（真实章节中的逐字设计证据，如随机化描述）。
- `dimensions`：覆盖该类型全部维度。`judgment ∈ supported / concern / not_reported / not_assessable`；每条写理由与 0–1 置信度。
  - 非弃权判断必须附 ≥1 条 `{section_id, quote}`，quote 在该节文本中逐字（空白折叠）出现；章节错误或伪造引文会被拒绝。
  - `not_assessable` 必须写 `missing_info`（缺什么证据）；不得用于偷懒跳过有证据的维度。
  - 仅摘要模式：所有 `fulltext_required` 维度强制 `not_assessable`；空文本：全部弃权。
- `bias_domains`：覆盖该类型全部领域。`state ∈ definite / probable / no_sign / insufficient`；前三者必须附逐字证据，`insufficient` 必须写理由。
- `review_flags`：可选人工复核入口，`target_id` 必须是已知维度/领域，写 issue 与建议动作。
- 不要手写 `overall_grade`；如填写必须与规则推导一致。

### 4. 机械校验与分级

```bash
python3 /skills/weekly-skill/scripts/appraisal.py appraise --inventory /app/work/appraisal/inventory.json --assessment /app/work/appraisal/assessment.json --out /app/work/appraisal/appraisal.json
```

脚本校验全量覆盖、证据逐字可定位、弃权理由、置信度范围与模式约束，然后按规则推导等级：全部弃权 → `insufficient_evidence`；任一关键维度 concern → `high`；任一 concern 或关键维度 not_reported → `moderate`；否则 `low`。输出含计数、关键 concern 清单、复核队列与不确定性（弃权缺口、摘要范围限制）。

### 5. 映射到原输出契约

把 `appraisal.json` 映射到 `/app/output/result.json`：输入标识、研究类型与文本模式、逐维度判断/证据/理由/置信度、偏倚领域四态、推导等级与规则、复核入口、不确定性。仅摘要或空文本时必须在限制中写明评价范围。契约占用同名字段时忠实采用原字段。

### 6. 独立复核

```bash
python3 /skills/weekly-skill/scripts/appraisal.py check --inventory /app/work/appraisal/inventory.json --appraisal /app/work/appraisal/appraisal.json --result /app/output/result.json
```

`check` 从评价表重建判定并对整个文档全量重算比对（判断、证据、等级、不确定性任何篡改失败），再递归校验契约 Schema、`case_id`、诚实状态、全部维度/领域 ID 可追溯、结果判断与等级一致性、文本模式如实。

## 异常处理

| 情况 | 处理 |
|---|---|
| 全文不可得/仅摘要 | `abstract_only` 模式；全文必需维度强制弃权并记录范围限制 |
| 无任何可读文本 | `empty` 模式；全部弃权，等级 insufficient_evidence，合法交付 |
| 图表不可解析 | 相关维度 not_assessable 并写明缺失证据；不猜测图表内容 |
| 研究类型不明 | 必须用原文设计证据定类型；无证据则选最保守类型并说明 |
| 关键证据缺失 | not_reported（原文未报告）或 not_assessable（无法判断），二者区分 |
| 预印本/语言特殊 | 如实记录文本状态；不声称经过同行评审 |
| 中途预算不足 | 保留已校验部分评价表与未完成维度清单，不标完整 |

## 适用范围与资源

适用于给定文献文本的研究设计、证据充分性、偏倚风险与报告完整性评价辅助；不替代双人正式评审，不对未提供文本做判断。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/appraisal.py`：文本盘点、量表校验、证据锚定、推导分级与最终门禁。
- `references/rubrics.json`：四种研究类型的维度与偏倚领域量表（版本 1.0.0）。
- `references/appraisal-rules.md`：判断边界、证据要求、四态偏倚、分级阈值与弃权规则。
- `references/runtime-and-output.md`：路径、状态与提交前自查。
- `references/minimal-example.md`：实际运行验证过的合成最小示例，非正式答案。
