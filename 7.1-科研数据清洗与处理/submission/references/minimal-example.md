# 最小调用示例（合成示意，非正式案例结果）

以下数据为合成演示，不代表任何真实数据集、正式测试案例或测评得分。

## 示例输入 `original.csv`

```csv
sample_id,date,conc,unit
S-01 ,2024/03/05,0.52,mg/L
s-01,2024/03/05,0.52,mg/L
S-02,2024/03/06,-999,mg/L
```

字典约定：`-999` 为缺失编码；`sample_id` 大写；工单要求浓度统一为 µg/L，按 `sample_id+date` 去重保留首条。

## 示例规则 `rules.json`

```json
{
  "missing_tokens": ["", " ", "-999"],
  "columns": {
    "sample_id": {"operations": [
      {"action": "normalize_key", "case": "upper", "reason": "字典：编号大写，空格为存储故障"}]},
    "date": {"operations": [
      {"action": "normalize_date", "formats": ["%Y-%m-%d", "%Y/%m/%d"], "reason": "工单：统一 ISO 日期"}]},
    "conc": {"operations": [
      {"action": "to_missing", "tokens": ["-999"], "reason": "字典：-999 是缺失编码"},
      {"action": "convert_unit", "from": "mg/L", "to": "ug/L", "factor": 1000, "decimals": 3,
       "reason": "工单：目标单位 ug/L，1 mg/L = 1000 ug/L"}]}
  },
  "dedupe": {"key": ["sample_id", "date"], "keep": "first", "reason": "同一样品同日期为重复导出"}
}
```

## 调用

```bash
python3 scripts/cleaning.py profile --data original.csv --out profile.json
python3 scripts/cleaning.py clean --data original.csv --rules rules.json --out clean
python3 scripts/cleaning.py check --original original.csv --cleaned clean/cleaned.csv \
  --changes clean/changes.json --removed clean/removed_rows.json \
  --flags clean/flags.json --rules rules.json --report clean/report.json
```

## 示意输出

`clean/cleaned.csv`：

```csv
sample_id,date,conc,unit
S-01,2024-03-05,520.0,mg/L
S-02,2024-03-06,,mg/L
```

`clean/changes.json`（节选）：

```json
[
  {"row_index": 0, "column": "sample_id", "original": "S-01 ", "new": "S-01",
   "rule": "normalize_key", "reason": "字典：编号大写，空格为存储故障", "note": "key_normalization"},
  {"row_index": 0, "column": "conc", "original": "0.52", "new": "520.0",
   "rule": "convert_unit", "reason": "工单：目标单位 ug/L，1 mg/L = 1000 ug/L", "note": "unit_conversion"},
  {"row_index": 2, "column": "conc", "original": "-999", "new": "",
   "rule": "to_missing", "reason": "字典：-999 是缺失编码", "note": "missing_token"}
]
```

`clean/report.json`（节选）：`rows_in=3, rows_out=2, duplicates_removed=1, cells_changed=6`，`per_column.conc.missing_out=1`。

注意：`unit` 列保留原值 `mg/L` 是刻意的——本例工单只要求换算数值列；若工单要求同步改写单位标签，需为 `unit` 列另声明带理由的规范化操作，而不是静默改标签。`check` 输出 `{"status": "checked", ...}` 后方可交付。