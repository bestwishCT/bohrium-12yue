# 七类检查项与判定规则

本规则由 `scripts/feasibility.py validate` 机械执行；本文解释意图与边界。

## 检查项类别（每版本必须全覆盖）

1. `hypotheses_variables`：假设可检验、变量有操作定义与测量方式。
2. `controls`：对照能排除混杂，与研究目标匹配。
3. `equipment_materials`：设备型号/精度/附件、耗材规格与现有条件比对。
4. `time_cost`：设备占用、人工、等待、检测周转的估算有依据。
5. `parameter_ranges`：参数容差有设备手册/安全阈值依据。
6. `risk_anomaly`：失败模式、降级路径、转人工节点。
7. `ethics_safety`：动物/人体/危险试剂/个人数据对应的审批层级与材料。

## 判定枚举

- `pass`：方案原文有逐字定位 + 案例证据支撑，且资源/阈值核验通过。章节为空不得 pass。
- `conditional`：可行但必须列具体条件（`conditions` 非空）。
- `fail`：与资源、阈值或审批硬性冲突。
- `missing_info`：方案没写；必须列 `missing_fields`。"没写"≠"满足"。
- `not_applicable`：必须给 `reason`。

每项都要 `basis`：判定依据来自 SOP、设备手册、伦理规范条目还是清单行。

## 资源四态

- `available`：设备在清单且 `available_from_day ≤ start_day`；材料在清单且数量 ≤ 库存。
- `outsource` / `procure`：附 `required_action`。procure 到货日 = `order_day + lead_time_days`，必须 ≤ `need_by_day`，否则降级。
- `unavailable`：附行动；直接推动结论 infeasible。
- 不在清单的设备/材料不得声称 available；无货期依据不得声称 procure。

## 时间与样本估算

- 四分量与方案 `time_components` 逐项一致；`total_days = max(equipment_days, labor_days) + waiting_days + detection_days`。
- `start_day` 与方案一致；`finish_day = start_day + total_days` 超过 `window_end_day` 时 time_cost 必须有 conditional/fail 项，结论不得 feasible。
- 方案无分量：给逐字 `estimation_basis`，time_cost 不得 pass。

## 伦理与参数硬门槛

- 涉及 animal/human 且审批非 approved：ethics_safety 不得 pass，结论至多 conditional。
- 参数值超出匹配的设备 limits 或安全 max_*：parameter_ranges 必须有 conditional/fail 项；无界可查不得 pass。

## 结论推导（机械）

任何 fail 或 unavailable → `infeasible`；否则任何 conditional/missing_info/伦理未批/超时间窗 → `conditional`；否则 `feasible`。申报结论必须等于推导结论，并写 `conclusion_reason`。
