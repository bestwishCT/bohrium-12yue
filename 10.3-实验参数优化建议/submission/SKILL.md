---
name: bounded-parameter-advisor
description: Produce executable experimental parameter advice under finite domains and device/material/safety constraints. Computes feasible domains by bound intersection, requires every recommended value to carry a verbatim input basis and a recomputed constraint_check, distinguishes predicted responses (with uncertainty and history refs) from measured results (traceable to history, never fabricated), and recomputes run-count/cost/time arithmetic against the case cost contract with explicit stopping criteria. Use for 实验参数优化、参数建议、bounded_parameter_optimization, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 实验参数优化建议

## 目标

给定研究问题、有限参数域与设备/材料/安全约束，产出一份可以拿去开机的参数方案：关键参数、建议值、可行区间、响应指标口径与验证方式、搜索策略与停止判据、实验成本与时间预算。每条权衡有响应指标与成本口径支撑，整条链路可被他人按记录复跑。不做文献综述或替代实验执行。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`。案例的参数域、limits、成本契约、历史数据与 `output_contract` 优先于通用默认值。
2. 可行域由脚本计算：参数有限域 ∩ 设备量程 ∩ 材料耐受 ∩ 安全阈值。建议值必须落在可行域内；域外值拒绝，或标 `needs_human_confirmation` 并挂阻断确认项（提案状态降为 needs_confirmation）。
3. 每条建议附逐字 `basis.quote` 与 `constraint_check`；constraint_check 的上下限与 within 必须与脚本重算一致，不得自报宽松边界。
4. 响应预测标 `predicted` 并披露不确定度与历史引用；标 `measured` 的数值必须能在被引历史 run 中逐值找到。不得编造实验结果。
5. 成本/时间由脚本按案例成本契约重算：`per_run = 机时×费率 + 耗材`，`total = n_runs×per_run`，`total_hours = n_runs×机时`；超预算/超通量/超时间窗必须降 scope 或挂阻断确认项。
6. 无可行解时诚实输出 `infeasible` 与冲突解释，不造一个"看起来能跑"的值。
7. `/app/output/result.json` 含正确 `case_id` 与原契约全部字段；中间文件放 `/app/work`，尽早保存诚实部分结果。

## 执行流程

### 1. 计算可行域

```bash
python3 /skills/weekly-skill/scripts/optimize.py domains --case /input/case.json --out /app/work/params/domains.json
```

脚本仅依赖 Python 3.9+ 标准库。它逐参数输出：有限域、生效边界及来源（device/material/safety）、可行取值集合、冲突说明，以及网格规模 `grid_size`（各参数可行取值数之积）。参数为空时拒绝：诚实报告 insufficient_input。某参数可行集为空 → 整体 `infeasible`，列出冲突边界。

案例字段名不同则先映射成期望结构并记录到 `/app/work/params/mapping.md`，见 [minimal-example.md](references/minimal-example.md)。

### 2. 先保存可恢复的部分结果

按原契约创建 `/app/output/result.json` 骨架（正确 case_id、部分状态、已算可行域与限制），随后增量更新。

### 3. 填写参数提案

阅读 [parameter-rubric.md](references/parameter-rubric.md)，写 `/app/work/params/proposal.json`：

- `recommendations[]`：param、value、unit（与案例一致）、逐字 basis、constraint_check（lower/upper/within，无界为 null）、response_link（metric_id、expected_effect、kind=predicted/measured、predicted 带 uncertainty 与 history_refs；measured 带 value 与 history_refs）。
- `search_strategy`：method ∈ {grid, sequential, bayesian, staged}；initial_points 必须全部在可行域内；rounds、points_per_round 为正整数；stopping_criterion 必填。grid 法 n_runs 应等于 grid_size，否则给 subset_reason。
- `budget_plan`：n_runs = rounds×points_per_round；per_run_cost/total_cost/total_hours 先按成本契约自算，脚本会重算比对。
- `status`：executable / needs_confirmation / infeasible；域外待确认值或超预算必须 needs_confirmation 并挂对应 topic 的阻断确认项。
- 无可行解：status=infeasible、recommendations=[]、conflict_explanation 点名冲突参数。

### 4. 机械校验

```bash
python3 /skills/weekly-skill/scripts/optimize.py validate --case /input/case.json --proposal /app/work/params/proposal.json --out /app/work/params/audit.json
```

脚本重算可行域（不信任任何中间文件）、逐值判定域内成员、核对 constraint_check、逐字依据、响应口径与历史溯源、初始点可行性、停止判据、run 数一致性与成本/时间算术、预算与通量门槛。失败修真实问题，不绕过校验。

### 5. 映射到原契约并终检

把提案、可行域摘要（grid_size、feasible_values）、重算成本、确认项与不确定性映射进 `/app/output/result.json`，然后：

```bash
python3 /skills/weekly-skill/scripts/optimize.py check --case /input/case.json --audit /app/work/params/audit.json --result /app/output/result.json
```

`check` 重验嵌入提案、递归 JSON Schema、case_id、状态诚实性、提案状态与审计一致、grid_size 与 feasible_values 与重算一致。部分完成不能通过终检；非机读契约给警告须人工补核。再逐项核对 [runtime-and-output.md](references/runtime-and-output.md)。

## 异常处理

| 情况 | 处理 |
|---|---|
| 无可行解/约束冲突 | domains 标 infeasible 并列冲突边界；提案诚实 infeasible，不造值 |
| 数据缺失（无历史/成本契约） | 相关预测/成本标待确认；成本契约不全时拒绝虚算 |
| 设备报错/指标矛盾 | 记录实际错误；矛盾指标不得同时声称达标，挂专家确认 |
| 建议值越界 | 拒绝或 needs_human_confirmation + 阻断确认 |
| 预算/通量/时间窗超限 | 降 scope 或挂 budget/equipment/schedule 阻断确认 |
| 参数为空 | domains 拒绝；诚实报告 insufficient_input |
| 中途预算不足 | 保留已校验部分与未完成清单，不标完整 |

## 适用范围与资源

适用于有限参数域与显式约束下的参数建议与搜索规划；不声称实时贝叶斯优化服务或真实实验执行。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/optimize.py`：domains / validate / check。
- `references/parameter-rubric.md`：可行域、响应口径、搜索与成本规则。
- `references/runtime-and-output.md`：路径、状态与提交前自查。
- `references/minimal-example.md`：合成输入、调用与实际运行输出，非正式答案。
