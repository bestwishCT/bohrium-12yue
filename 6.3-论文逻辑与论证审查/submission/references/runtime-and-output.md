# 运行路径、输出与自查

## 路径约定

- 输入：`/input/case.json`、`/input/task.md` 及实际关联材料。
- 中间：`/app/work/logic/inventory.json`、`logic.json`、`audit.json`。
- 最终：`/app/output/result.json`（含 `case_id` 与原 `output_contract` 全部字段）。
- Skill 安装位置：`/skills/weekly-skill`。脚本仅用 Python 3.9+ 标准库，无网络。

## result.json 最小语义

| 块 | 内容 |
|---|---|
| 主张清单 | `claims[]`：claim_id、kind、support_level、逐字证据、linked_findings、missing_info、rationale |
| 审查报告 | `findings[]`：finding_id、facet、category、logic_type、status、verdict、severity、severity_basis、location（section_id+locator+逐字 quote）、evidence、basis、suggestion |
| 结果状态 | `status` 诚实取值；`facet_coverage[]` 四检查面、`category_coverage[]` 六类、`section_review[]` 逐章节通读记录；`pending[]` 待复核清单 |
| 不确定性 | `uncertainty[]`：材料缺失、截断、引用不可得、范围受限 |

原契约字段名与允许值优先；本表是语义底线，不是固定字段名清单。

## 提交前自查

1. `case_id` 与输入一致；契约字段逐一存在且类型正确。
2. 主张清单全量判定；四检查面、六类覆盖、逐章节通读无静默缺项。
3. 所有 quote 逐字可回查；跨章节矛盾双侧证据齐全。
4. 转述/假设未被误报为作者缺陷（或已有 attribution_check）。
5. 建议可执行；严重度有依据；待复核有 missing_info。
6. `pending` 列出全部 needs_recheck；未通读章节有原因且未宣称 complete。
7. `check` 退出码 0；有警告时已人工补核非标准契约字段。
8. 无虚构主张、证据、人工复核或基准分数；部分结果不标 complete。
