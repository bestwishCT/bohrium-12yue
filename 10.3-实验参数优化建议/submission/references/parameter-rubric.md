# 参数建议规则与判定边界

本规则由 `scripts/optimize.py` 机械执行；本文解释意图与边界。

## 可行域（domains）

- 每个参数必须有有限数值域 `domain` 与单位 `unit`。
- 生效边界 = 设备 `limits.device[name]`（[lo,hi]）∩ 材料 `limits.material[name_max/name_min]` ∩ 安全 `limits.safety[name_max/name_min]`。
- 可行取值 = domain 中落在生效边界内的值（去重排序）。`grid_size` = 各参数可行取值数之积。
- 任一参数可行集为空 → 整体 infeasible，冲突说明点名参数与冲突边界。

## 建议值（recommendations）

- value 必须是可行取值集合的成员（有限域成员判定，不只是区间判定）。
- 域外值：拒绝；或 `status: needs_human_confirmation` + 提案 needs_confirmation + 描述含参数名的阻断确认项。
- `constraint_check`：lower/upper 与重算生效边界一致（无界为 null），within 与数值判定一致。自报宽松边界会被拒绝。
- `basis.quote` 在案例输入中逐字出现；unit 与案例声明一致。

## 响应指标（response_link）

- metric_id 必须是案例声明的响应指标；expected_effect 非空。
- `predicted`：必须披露 uncertainty 与 ≥1 个有效 history_refs；预测不是实测。
- `measured`：value 必须与被引 history run 的该指标值逐值相符（容差 0.01）；找不到即判编造实验结果。

## 搜索策略（search_strategy）

- method ∈ {grid, sequential, bayesian, staged}。
- initial_points 每个赋值都在可行域内；rounds、points_per_round 正整数；stopping_criterion 非空（收敛可判定）。
- grid 法：n_runs = grid_size，或给 subset_reason 说明裁剪依据。
- n_runs = rounds × points_per_round。

## 成本与时间（budget_plan）

- 重算：per_run = machine_hours_per_run × machine_hour_rate + consumables_per_run；total_cost = n_runs × per_run；total_hours = n_runs × machine_hours_per_run。
- 申报值与重算不符（容差 0.01）即失败。
- total_cost ≤ budget、n_runs ≤ max_runs、total_hours ≤ time_window_hours；超限降 scope 或挂对应 topic（budget/equipment/schedule）阻断确认并 needs_confirmation。
- 成本契约不全：拒绝虚算，标待确认。

## 状态

- executable：全部硬检查通过且无阻断确认。
- needs_confirmation：存在域外待确认值或超限待确认。
- infeasible：仅当可行域为空；recommendations 为空且 conflict_explanation 点名冲突参数。
