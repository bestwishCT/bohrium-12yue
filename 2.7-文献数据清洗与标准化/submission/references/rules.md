# 规则库与单位表

## 规则编号（脚本内置，check 重算核验）

- **R01 字段映射**：field_raw 先精确匹配 field_map，再按去空白+casefold 匹配。未映射 → review(unmapped_field)。映射条目必须给 target_field 与 target_unit。
- **R02 数字解析**：按行 locale。en-US：`,` 千分位、`.` 小数；de-DE：`.` 千分位、`,` 小数。区间分隔符 – — ~ " to " " - " "-"，两端各自按 locale 解析，输出 {min, max}（自动升序），不取中点。缺失 token：空串、NA、N/A、NR、ND、not reported、missing、-、null → null（转 R05）。
- **R03 单位换算**：量纲向量 (kg, m, s, mol, K, A) + SI 因子。换算因子 = factor(原单位)/factor(目标单位)，公式写入 changes。未知单位、量纲不符 → review(unknown_or_incompatible_unit)。degC/degF 仅整体单位，仿射换算到 K。
- **R04 重复判定键**：(source_id, target_field, substance, condition, 规范化值 JSON, target_unit)。完全一致 → 并入首行 merged_row_ids；任何一项不同 → 独立行。跨来源不合并（可能是重复实验而非重复记录）。
- **R05 不插补**：缺失输入 → null 输出，status missing。

## 单位表

基础：g, m, s, min, h, mol, K, A, L, Pa, bar, atm, J, eV, W, N, V, Hz, C, 1/dimensionless。
词头：n, u/µ/μ, m, c, d, da, k, M, G。
复合：`mg/g`、`g/L`、`kg*m^2/s^2`（`**` 与 `^` 等价，指数可负）。
示例：g/g → mg/g 因子 1000；h → min 因子 60；mg/L → g/L 因子 1e-3。

## 输出文件

- cleaned.json：`{case_id, output_contract, rows: [{row_id, source_id, locator, target_field, value, unit, status: ok|missing, context, merged_row_ids, rules_applied}]}`
- changes.jsonl：每行 `{row_id, rule_id, field, before, after, formula}`
- review.json：`[{row_id, source_id, reason, field_raw, raw_value, raw_unit, detail?}]`
- report.json：`{input_rows, cleaned_rows, merged_rows, missing_values, review_rows, rule_ids}`；不变式 cleaned+merged+review=input。

## 追溯口径

任一输出值 → cleaned.row_id（或 merged_row_ids）→ records 输入行 → source_id+locator 回原始文献。任一改动 → changes 的 rule_id+before/after+formula。check 用同一纯函数重算全部输出并逐行比对：手改 cleaned/review/changes 都会被拒绝；正确做法是改输入或规则配置后重跑。
