# 最小调用示例（合成示意，非正式案例答案）

以下输入、输出均为本地合成示意，仅说明接口与流程；不是任何正式案例的结果。完整合成夹具见赛题目录 `tests/regression.py`。

## 输入结构（case.json 期望字段）

真实案例字段名不同则先映射并记录映射关系。最小结构（节选）：

```json
{
  "case_id": "synthetic-results-001",
  "series": [
    {"series_id": "s1", "metric": "absorbance", "unit": "OD", "x_key": "time_h",
     "points": [{"point_id": "p1", "x": 0, "value": 0.10, "batch": "B1", "replicate_group": "g1"},
                {"point_id": "p8", "x": 7, "value": 2.90, "batch": "B1", "replicate_group": "g2"},
                {"point_id": "p10", "x": 9, "value": 3.00, "batch": "B1", "replicate_group": "g2"}]},
    {"series_id": "s2", "metric": "signal", "unit": "mV", "x_key": "time_h",
     "points": [{"point_id": "r1", "x": 0, "value": 1.0, "replicate_group": "g3"},
                {"point_id": "r2", "x": 1, "value": 1.1, "replicate_group": "g3"}]}
  ],
  "instrument": {"range": [0.0, 3.0]},
  "thresholds": {"robust_z": 3.5},
  "logs": [{"log_id": "L1", "text": "Device log: detector saturated at 3.0 OD on channel 2 during run 8."}],
  "output_contract": {"type": "object", "required": ["case_id", "status", "interpretation", "flagged_total", "uncertainty"]}
}
```

解释（interpretation.json）关键片段——异常带重算偏离度与处理状态：

```json
{"point_id": "p8", "series_id": "s1", "deviation": 30.46, "method": "robust_z", "threshold": 3.5,
 "comparison_basis": "series median/MAD", "explanation_status": "explained", "cause_refs": ["C1"]}
```

## 调用

```bash
python3 /skills/weekly-skill/scripts/interpret.py stats --case /input/case.json --out /app/work/interpret/stats.json
python3 /skills/weekly-skill/scripts/interpret.py validate --case /input/case.json --interpretation /app/work/interpret/interpretation.json --out /app/work/interpret/audit.json
python3 /skills/weekly-skill/scripts/interpret.py check --case /input/case.json --audit /app/work/interpret/audit.json --result /app/output/result.json
```

## 实际运行输出（本地合成输入，路径已规范化）

stats（完整夹具 s1 含 10 点，p8=2.90 越阈、p10=3.00 越阈且饱和；s2 仅 2 点重复不足）：

```json
{
  "status": "ok",
  "series_count": 2,
  "flagged_total": 3,
  "directions": {"s1": "increasing", "s2": "increasing"},
  "flagged_outliers": {"s1": ["p8", "p10"], "s2": []},
  "saturated": {"s1": ["p10"], "s2": []},
  "data_issues": [{"series_id": "s2", "issue": "insufficient_replicates", "object_id": "g3"}],
  "stats": "/app/work/interpret/stats.json"
}
```

flagged_total=3 为 s1 越阈 2 + 饱和 1 的计数；anomalies 需处理的去重点为 p8、p10。

## 结果映射要点

`/app/output/result.json` 按原契约嵌入五段 `interpretation`、`flagged_total`（与重算一致）、正确 `case_id` 与 `uncertainty`。示意输出到此为止；正式案例由平台运行产生。
