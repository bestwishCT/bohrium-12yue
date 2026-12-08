# 最小调用示例（合成示意，非正式案例答案）

以下输入、输出均为本地合成示意，仅说明接口与流程；不是任何正式案例的结果。完整合成夹具见赛题目录 `tests/regression.py`。

## 输入结构（case.json 期望字段）

真实案例字段名不同则先映射并记录映射关系。最小结构（节选）：

```json
{
  "case_id": "synthetic-params-001",
  "parameters": [{"name": "temperature", "unit": "C", "domain": [60, 70, 80, 90, 100]},
                 {"name": "time", "unit": "h", "domain": [1, 2, 3]}],
  "limits": {"device": {"temperature": [20, 90]}, "material": {"temperature_max": 85}, "safety": {"temperature_max": 80}},
  "responses": [{"metric_id": "yield", "unit": "%", "direction": "maximize", "measurement": "HPLC peak area ratio", "acceptable_variation": 2}],
  "history": [{"run_id": "h1", "params": {"temperature": 70, "time": 2}, "responses": {"yield": 55}},
              {"run_id": "h2", "params": {"temperature": 80, "time": 2}, "responses": {"yield": 62}}],
  "costs": {"machine_hour_rate": 50, "machine_hours_per_run": 2, "consumables_per_run": 30, "budget": 3000, "max_runs": 20, "time_window_hours": 40},
  "sources": [{"source_id": "manual", "text": "... safety policy caps temperature at 80 C."}],
  "output_contract": {"type": "object", "required": ["case_id", "status", "proposal", "grid_size", "feasible_values", "uncertainty"]}
}
```

提案（proposal.json）关键片段——建议值带逐字依据与重算约束检查：

```json
{"param": "temperature", "value": 80, "unit": "C",
 "basis": {"quote": "safety policy caps temperature at 80 C", "source": "manual"},
 "constraint_check": {"lower": 20, "upper": 80, "within": true},
 "response_link": {"metric_id": "yield", "expected_effect": "higher yield within the safe window",
                   "kind": "predicted", "uncertainty": "±3 percentage points from history spread", "history_refs": ["h1", "h2"]}}
```

## 调用

```bash
python3 /skills/weekly-skill/scripts/optimize.py domains --case /input/case.json --out /app/work/params/domains.json
python3 /skills/weekly-skill/scripts/optimize.py validate --case /input/case.json --proposal /app/work/params/proposal.json --out /app/work/params/audit.json
python3 /skills/weekly-skill/scripts/optimize.py check --case /input/case.json --audit /app/work/params/audit.json --result /app/output/result.json
```

## 实际运行输出（本地合成输入，路径已规范化）

domains（temperature 域 [60..100] ∩ 设备 [20,90] ∩ 材料 ≤85 ∩ 安全 ≤80 → [60,70,80]；time 无界 → [1,2,3]）：

```json
{"status": "ok", "grid_size": 9,
 "feasible_values": {"temperature": [60.0, 70.0, 80.0], "time": [1.0, 2.0, 3.0]},
 "conflicts": [], "domains": "/app/work/params/domains.json"}
```

validate（完整夹具：grid 3×3，n_runs 9）：

```json
{
  "status": "executable",
  "error_count": 0,
  "errors": [],
  "warnings": [],
  "computed": {"grid_size": 9, "feasible_values": {"temperature": [60.0, 70.0, 80.0], "time": [1.0, 2.0, 3.0]},
               "per_run_cost": 130, "total_cost": 1170, "total_hours": 18},
  "audit": "/app/work/params/audit.json"
}
```

成本重算：per_run = 2×50 + 30 = 130；total = 9×130 = 1170 ≤ 3000；total_hours = 9×2 = 18 ≤ 40。

## 结果映射要点

`/app/output/result.json` 按原契约嵌入 `proposal`、`grid_size`、`feasible_values`（与重算一致）、正确 `case_id` 与 `uncertainty`。示意输出到此为止；正式案例由平台运行产生。
