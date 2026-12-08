# 最小调用示例（合成示意，非正式案例答案）

以下输入、输出均为本地合成示意，仅说明接口与流程；不是任何正式案例的结果。完整合成夹具见赛题目录 `tests/regression.py`。

## 输入结构（case.json 期望字段）

真实案例字段名不同则先映射并记录映射关系。最小结构（节选）：

```json
{
  "case_id": "synthetic-feasibility-001",
  "plans": [{"plan_id": "P1", "versions": [
    {"version": "v1",
     "sections": {"hypotheses_variables": "H1: temperature raises yield; ...", "controls": "Blank and positive control ...",
                  "equipment_materials": "Uses oven-01 and 50 g reagent-a from existing stock.",
                  "time_cost": "Equipment 4 days, labor 6 days, waiting 3 days, detection 2 days.",
                  "parameter_ranges": "Reaction temperature 120 C within oven range 20-250 C.",
                  "risk_anomaly": "If no signal in two batches, stop and verify catalyst.",
                  "ethics_safety": "No animal or human samples; standard chemical hygiene applies."},
     "requirements": {"materials": [{"material_id": "reagent-a", "quantity": 50, "need_by_day": 10}],
                      "parameters": [{"name": "temperature", "value": 120, "unit": "C"}],
                      "samples": {"count": 30, "involves": "none"}, "start_day": 5},
     "time_components": {"equipment_days": 4, "labor_days": 6, "waiting_days": 3, "detection_days": 2}}
  ]}],
  "resources": {
    "equipment": [{"equipment_id": "oven-01", "available_from_day": 2, "limits": {"temperature_c": [20, 250]}}],
    "materials": [{"material_id": "reagent-a", "stock": 100, "lead_time_days": 7, "order_day": 0}],
    "ethics": {"animal": "approved", "human": "not_submitted"},
    "safety": {"max_temperature_c": 200}, "window_end_day": 40
  },
  "output_contract": {"type": "object", "required": ["case_id", "status", "reviews", "computed", "uncertainty"]}
}
```

审查文件（review.json）关键片段——判定带逐字定位、证据与依据：

```json
{"item_id": "P1-v2-parameter_ranges", "category": "parameter_ranges", "verdict": "conditional",
 "locator": {"section": "parameter_ranges", "quote": "Reaction temperature 300 C proposed"},
 "evidence": [{"quote": "Reaction temperature 300 C proposed"}],
 "basis": "resources.equipment[0] limits 20-250 C; safety max 200 C",
 "conditions": ["reduce temperature to <= 200 C or obtain a documented safety waiver"]}
```

## 调用

```bash
python3 /skills/weekly-skill/scripts/feasibility.py extract --case /input/case.json --out /app/work/review
# 核对盘点后把 inventory.json 的 input_verified 改为 true，填写 review.json
python3 /skills/weekly-skill/scripts/feasibility.py validate --case /input/case.json --inventory /app/work/review/inventory.json --review /app/work/review/review.json --out /app/work/review/audit.json
python3 /skills/weekly-skill/scripts/feasibility.py check --case /input/case.json --audit /app/work/review/audit.json --result /app/output/result.json
```

## 实际运行输出（本地合成输入，路径已规范化）

extract：

```json
{"status": "extracted", "case_id": "synthetic-feasibility-001", "requires_input_verification": true, "plan_version_count": 2, "missing_inputs": [], "inventory": "/app/work/review/inventory.json", "review_template": "/app/work/review/review.template.json"}
```

validate（完整夹具含 v1 全 pass、v2 超温 + 空风险章节 + kit-b 采购）：

```json
{
  "status": "ok",
  "error_count": 0,
  "errors": [],
  "computed": {
    "P1@v1": {"derived_conclusion": "feasible", "total_days": 11, "finish_day": 16, "material_arrivals": {}},
    "P1@v2": {"derived_conclusion": "conditional", "total_days": 11, "finish_day": 16, "material_arrivals": {"kit-b": 14}}
  },
  "audit": "/app/work/review/audit.json"
}
```

时间重算：max(4, 6) + 3 + 2 = 11 天，start_day 5 → finish_day 16；kit-b 到货 = 0 + 14 = 14 ≤ need_by_day 20。

## 结果映射要点

`/app/output/result.json` 按原契约嵌入逐版本 `reviews`、`computed`（与重算一致）、正确 `case_id` 与 `uncertainty`。示意输出到此为止；正式案例由平台运行产生。
