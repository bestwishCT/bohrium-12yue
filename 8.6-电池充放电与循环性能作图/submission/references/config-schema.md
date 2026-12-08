# 配置与数据口径（合成约定，正式案例以输入为准）

## 要求.json 字段

| 字段 | 类型 | 说明 |
|---|---|---|
| case_id | string | 案例标识，写入 result.json |
| active_mass | {value, unit} | 活性物质量；unit ∈ g/mg/ug（µg 亦接受）；value > 0 |
| capacity_unit | string | CSV 容量列单位：mAh/Ah/uAh |
| capacity_type | string | 保持率与主指标采用的容量：charge 或 discharge |
| retention_baseline_cycle | int ≥ 1 | 保持率基准循环号；缺数据即失败 |
| coulombic_efficiency | string | discharge_over_charge 或 charge_over_discharge |
| cycle_range | [lo, hi] | 可选，闭区间过滤 |
| figure_width_mm | number | 40..400，默认 160 |
| columns | object | 可选显式列名映射：cycle/step/capacity/charge_capacity/discharge_capacity |

## CSV 布局与列名别名

- 宽表：`cycle, charge_capacity, discharge_capacity`。
- 长表：`cycle, step, capacity`；step 值 charge/charging/chg/c/充电 → 充电；discharge/discharging/dis/d/放电 → 放电；其余工步忽略并记录。
- 别名（大小写、空格、下划线不敏感）：cycle/cycle_number/cycle_index/循环/循环数/圈数；step/state/step_type/mode/工步/状态；capacity/cap/容量；charge_capacity/charge_cap/充电容量；discharge_capacity/discharge_cap/放电容量。
- 空串、NA、NaN、null、`-` 视为缺失，不是 0。

## 公式（全部按配置口径）

- mass_g = value × {g:1, mg:1e-3, ug:1e-6}
- cap_mAh = 原始值 × {mAh:1, Ah:1000, uAh:1e-3}
- 比容量(c) = cap_mAh(c) / mass_g，单位 mAh/g
- 保持率(c) = 比容量_type(c) / 比容量_type(baseline) × 100%
- CE(c) = (discharge/charge 或 charge/discharge，按配置) × 100%，需两值齐全且 > 0

## 缺失与重复规则

- 缺失循环：进入 metrics（值为 null）与 missing_cycles；曲线分段断开，不桥接。
- 缺失充/放电配对：该循环 CE 为 null，进入 missing_ce_cycles；平均 CE 只统计有值循环并在标注中写明 n。
- 同循环同工步多条不同记录：取最大值（累计记录假设）并写警告。
- 标注文本 `Retention@cycleN = ...%` 与 `Mean CE = ...% (定义, n=...)` 与 metrics 同源生成。

## 合成数值示例（非正式答案）

mass=2 mg、容量单位 mAh：0.48 mAh → 240 mAh/g；放电序列 0.48→0.44 mAh、基准循环 1 时第 5 循环保持率 = 0.44/0.48×100 ≈ 91.7%；CE(1) = 0.48/0.50×100 = 96%。
