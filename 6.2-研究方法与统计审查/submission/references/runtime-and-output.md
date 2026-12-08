# 运行路径、输出与自查

## 路径约定

- 输入：`/input/case.json`、`/input/task.md` 及实际关联材料。
- 中间：`/app/work/review/inventory.json`、`review.json`、`audit.json`。
- 最终：`/app/output/result.json`（含 `case_id` 与原 `output_contract` 全部字段）。
- Skill 安装位置：`/skills/weekly-skill`。脚本仅用 Python 3.9+ 标准库，无网络。

## result.json 最小语义

| 块 | 内容 |
|---|---|
| 审查报告 | `findings[]`：finding_id、facet、category、defect_nature、status、verdict、severity、location（section_id+locator+逐字 quote）、evidence、basis、suggestion |
| 依据与边界 | 每条 issue 附原文证据；needs_recheck 附 missing_info；未报告与做错分开 |
| 结果状态 | `status` 诚实取值；`facet_coverage[]` 五检查面、`category_coverage[]` 六类 checked 记录；`pending[]` 待复核清单；未检查项及原因 |
| 不确定性 | `uncertainty[]`：材料缺失、解析失败、统计输出缺失、范围受限 |

原契约字段名与允许值优先；本表是语义底线，不是固定字段名清单。

## 提交前自查

1. `case_id` 与输入一致；契约字段逐一存在且类型正确。
2. 五检查面、六类覆盖无静默缺项；每条 finding 登记进对应覆盖表。
3. 全部 lint 有处置；confirmed 关联判定且引文含实际统计文本；dismissed 有理由。
4. 所有 quote 逐字可回查；未报告条目未判 error。
5. `pending` 列出全部 needs_recheck；未检查面/类有原因。
6. `check` 退出码 0；有警告时已人工补核非标准契约字段。
7. 无虚构统计输出、样本量计算、人工复核或基准分数；部分结果不标 complete。
