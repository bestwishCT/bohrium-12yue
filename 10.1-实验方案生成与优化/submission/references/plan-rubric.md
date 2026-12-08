# 六要素填写规则与判定边界

本规则由 `scripts/plan.py validate` 机械执行；本文解释每条规则的意图与边界。

## 1. 假设与变量（hypotheses）

- 每条假设必须有 `statement`、至少一个自变量（`name`/`unit`/`levels`）、至少一个因变量（`name`/`unit`/`measurement`）与 `decision_criterion`。
- 操作定义优先：写"HPLC 峰面积比 against standard"，不写"产率"。判定标准必须可判真假（阈值、方向、比较对象）。
- `confounders` 列出已知混杂；每个重要混杂应能在对照或步骤中找到对应处置。

## 2. 对照组（controls）

- 类型枚举：`blank` / `positive` / `negative` / `dose_gradient`。
- 最低配置：一个 blank + 一个 positive/negative/dose_gradient。只有空白对照会被拒绝。
- 每个对照必须写 `excludes_confounder`（排除哪一类混杂）和逐字 `basis.quote`。对照与研究目标不匹配时，宁可重写也不要凑数。

## 3. 设备材料（steps[].equipment_id / materials）

- `equipment_id` 必须在案例设备清单中；不在清单时标 `equipment_status: needs_procurement` 并挂描述中含该 `step_id` 的阻断确认项。
- 材料必须在案例材料清单中，数量为正且不超过 `available_quantity`；单价取自案例，不得自造报价。

## 4. 时间成本（time_cost）

- 重算公式：`total_duration_hours = Σ(无并行组步骤时长) + Σ(每个并行组的最大时长)`。
- `total_cost = Σ(步骤材料数量 × 案例 unit_price)`，容差 0.01。
- `sample_size` 为正数。超出 `time_window_hours` 或预算：解决冲突，或挂阻断性 `schedule`/`budget` 确认项（状态降为 needs_confirmation）。

## 5. 参数范围（steps[].parameters）

- 每个参数：`name`、数值 `value`、`unit`、`allowed_range: [min, max]`、逐字 `basis.quote`（来源：设备手册、文献或预实验，写明 `source`）。
- 脚本按参数名匹配设备 `limits` 键前缀（如 temperature → temperature_c）与安全 `max_*`/`min_*` 阈值，取交集判定。
- 越界处置：拒绝；或 `status: needs_human_confirmation` + 描述中含 `step_id` 与参数名的阻断确认项。命中 `banned_operations`（子串匹配，大小写不敏感）一律拒绝。

## 6. 风险和异常（risks）

- 每条风险四要素齐全：`failure_mode`、`criterion`（可判定的触发判据）、`stop_loss`（止损点）、`fallback`（替代路径）。
- 常见失败模式至少考虑：污染、无信号、重复性差、样本不足；步骤以 `risk_refs` 回指风险 ID。

## 确认项与状态

- `confirmation_items[].topic ∈ {safety, ethics, equipment, expert, budget, schedule}`，`blocking` 为布尔。
- 存在任何阻断确认项 → 方案状态 `needs_confirmation`；否则 `executable`。终检禁止把 `needs_confirmation` 升格为 `executable`。
- 未经确认的建议不得写成可执行事实；这是硬门槛，不是措辞建议。
