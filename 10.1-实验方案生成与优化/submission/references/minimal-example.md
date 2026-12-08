# 最小调用示例（合成示意，非正式案例答案）

以下输入、输出均为本地合成示意，仅说明接口与流程；不是任何正式案例的结果。完整合成夹具见赛题目录 `tests/regression.py`。

## 输入结构（case.json 期望字段）

真实案例字段名不同则先映射并记录映射关系。最小结构：

```json
{
  "case_id": "synthetic-plan-001",
  "goal": "Determine whether reaction temperature raises the yield of ester X within 120 hours and a 5000 CNY budget.",
  "constraints": {
    "time_window_hours": 120,
    "budget": {"amount": 5000, "currency": "CNY"},
    "safety": {"max_temperature_c": 150, "banned_operations": ["open flame near ether"]}
  },
  "equipment": [{"equipment_id": "oven-01", "limits": {"temperature_c": [20, 200]}}],
  "materials": [{"material_id": "reagent-a", "unit_price": 10, "unit": "g", "available_quantity": 100}],
  "sources": [{"source_id": "manual-oven-01", "text": "Oven oven-01 operating range 20-200 C; recommended reaction window 80-120 C for ester X."}],
  "output_contract": {"type": "object", "required": ["case_id", "status", "plan", "plan_status", "computed", "confirmation_items", "uncertainty"]}
}
```

方案文件（plan.json）关键片段——每个参数带单位、允许区间与逐字依据：

```json
{
  "step_id": "S1", "action": "Heat reaction mixture at 100 C", "equipment_id": "oven-01",
  "duration_hours": 4, "parallel_group": "A",
  "parameters": [{"name": "temperature", "value": 100, "unit": "C", "allowed_range": [80, 120],
                  "basis": {"quote": "recommended reaction window 80-120 C for ester X", "source": "manual-oven-01"}}],
  "materials": [{"material_id": "reagent-a", "quantity": 10}], "risk_refs": ["R1"]
}
```

## 调用

```bash
python3 /skills/weekly-skill/scripts/plan.py extract --case /input/case.json --out /app/work/plan
# 核对盘点后把 /app/work/plan/inventory.json 的 input_verified 改为 true，填写 plan.json
python3 /skills/weekly-skill/scripts/plan.py validate --case /input/case.json --inventory /app/work/plan/inventory.json --plan /app/work/plan/plan.json --out /app/work/plan/audit.json
python3 /skills/weekly-skill/scripts/plan.py check --case /input/case.json --audit /app/work/plan/audit.json --result /app/output/result.json
```

## 实际运行输出（本地合成输入，路径已规范化）

extract：

```json
{"status": "extracted", "case_id": "synthetic-plan-001", "requires_input_verification": true, "missing_inputs": [], "inventory": "/app/work/plan/inventory.json", "plan_template": "/app/work/plan/plan.template.json"}
```

validate（完整夹具：3 步、2 并行 + 1 顺序、材料 10g+10g+100mL）：

```json
{
  "status": "executable",
  "error_count": 0,
  "errors": [],
  "warnings": [],
  "computed": {"total_duration_hours": 8.0, "material_cost": 700.0, "parallel_groups": {"A": 6.0}},
  "audit": "/app/work/plan/audit.json"
}
```

时长重算：并行组 A = max(4, 6) = 6h，顺序步骤 2h，合计 8h；成本重算：10×10 + 10×10 + 100×5 = 700。

## 结果映射要点

`/app/output/result.json` 按原契约嵌入 `plan`、`plan_status`（与审计一致）、`computed`（与重算一致）、`confirmation_items`、`uncertainty` 与正确 `case_id`。示意输出到此为止；正式案例由平台运行产生。
