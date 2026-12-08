# 最小调用示例（合成示意，非正式案例答案）

合成输入行：`{"row_id": "R001", "source_id": "P1", "locator": "Table 2 row 1", "field_raw": "adsorption capacity", "raw_value": "0.0125", "raw_unit": "g/g", "locale": "en-US", "context": {"substance": "biochar D", "condition": "pH 7"}}`，field_map 目标 q_e / mg/g。

```bash
python3 scripts/clean.py clean --records records.json --out work/
python3 scripts/clean.py check --records records.json --cleaned work/cleaned.json --changes work/changes.jsonl --review work/review.json --result result.json
```

示意 cleaned 行：`{"row_id": "R001", "target_field": "q_e", "value": 12.5, "unit": "mg/g", "status": "ok", "rules_applied": ["R01", "R02", "R03"]}`；changes 含 R03 记录 `formula: "g/g -> mg/g: value * 1000.0"`。

负例示意：把缺失行 R007 的 null 手改成 0、把不同 pH 条件的行并成一条、或删掉一条隔离行，check 重算比对都会非零退出。
