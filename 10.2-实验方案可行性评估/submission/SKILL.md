---
name: review-plan-feasibility
description: Assess feasibility of versioned experimental plans against seven constraint categories (hypotheses/variables, controls, equipment/materials, time/cost, parameter ranges, risk/anomaly, ethics/safety) with verbatim plan locators, four-state resource checks (available/outsource/procure/unavailable), recomputed lead-time and schedule arithmetic, and conclusions derived mechanically from item verdicts. "Not stated in plan" is never treated as satisfied; unapproved ethics or over-limit parameters cannot pass. Use for 实验方案可行性评估、方案审查、versioned_feasibility_review, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 实验方案可行性评估

## 目标

对一份（或多版本）具体实验方案完成七类约束的逐项审查：假设与变量、对照组、设备材料、时间成本、参数范围、风险与异常、伦理与安全。每条判断落到方案原文与资源清单行，结论可执行（"有条件可行"写清条件），换人按记录复跑可得相同结论。不负责实验执行、数据分析、文献综述或论文写作。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`。案例中的方案版本、资源清单、货期、伦理状态、时间窗与 `output_contract` 优先于通用默认值。
2. 每个方案版本都必须被审查，每个版本覆盖全部七类检查项；不得只审最新版本或静默漏项。
3. `pass/conditional/fail` 判断必须附方案原文逐字 `locator.quote` 与案例内逐字证据；"方案没写"只能判 `missing_info` 并列出缺失字段，绝不默认满足。
4. 资源状态四态：`available/outsource/procure/unavailable`。available 必须有清单行与库存/排期支撑；procure 的到货日 = 下单日 + 货期，赶不上需求日必须降级并给行动。
5. 结论由检查项判定机械推导：任何 fail 或 unavailable → infeasible；否则任何 conditional/missing_info（含伦理未批、超时间窗）→ conditional；否则 feasible。申报结论与推导不符即失败。
6. `/app/output/result.json` 含正确 `case_id` 与原契约全部字段；中间文件放 `/app/work`，尽早保存诚实部分结果。

## 执行流程

### 1. 盘点方案版本与资源

```bash
python3 /skills/weekly-skill/scripts/feasibility.py extract --case /input/case.json --out /app/work/review
```

脚本仅依赖 Python 3.9+ 标准库，生成 `inventory.json`（全部 plan_id@version、空章节清单、缺失资源输入）与 `review.template.json`（每版本七类空检查项，不是答案）。核对盘点与实际输入一致后把 `input_verified` 改为 `true`；未确认盘点会被 `validate` 拒绝。案例字段名不同则先映射并记录到 `/app/work/review/mapping.md`，期望结构见 [minimal-example.md](references/minimal-example.md)。无方案版本时脚本拒绝：诚实报告 insufficient_input。

### 2. 先保存可恢复的部分结果

按原契约创建 `/app/output/result.json` 骨架（正确 case_id、部分状态、已完成版本与限制），每审完一个版本就更新。

### 3. 逐项审查

阅读 [feasibility-rubric.md](references/feasibility-rubric.md)，把模板复制为 `/app/work/review/review.json` 逐条填写：

- 每个检查项：`category`、`verdict ∈ {pass, conditional, fail, missing_info, not_applicable}`、`locator`（章节 + 逐字引文）、`evidence`（案例内逐字引文）、`basis`（判定依据来自 SOP/设备手册/伦理规范/清单哪一行）。
- `conditional` 必须列具体条件；`missing_info` 必须列缺失字段；`not_applicable` 必须给理由。
- `resource_claims`：方案用到的每台设备、每种材料给四态之一；outsource/procure/unavailable 附 `required_action`。
- `time_estimate`：四分量（设备占用/人工/等待/检测天数）必须与方案 `time_components` 一致；`total_days = max(设备, 人工) + 等待 + 检测`；`start_day` 与方案一致。方案无分量时给逐字 `estimation_basis`，且 time_cost 不得判 pass。
- 伦理：方案涉及 animal/human 而审批非 approved 时，ethics_safety 不得 pass，写明审批路径与预计周期。
- 参数：脚本按参数名匹配设备 limits 与安全阈值；越界参数所在 parameter_ranges 必须有 conditional/fail 项；无界可查时不得 pass。

### 4. 机械校验

```bash
python3 /skills/weekly-skill/scripts/feasibility.py validate --case /input/case.json --inventory /app/work/review/inventory.json --review /app/work/review/review.json --out /app/work/review/audit.json
```

脚本重算：版本覆盖、七类覆盖、逐字定位与证据、空章节不得 pass、设备排期与库存、货期到货日、时间分量与总天数、时间窗、伦理门槛、参数越界、结论推导。失败修真实问题，不绕过校验。审计给出每版本 `derived_conclusion`、`finish_day`、`material_arrivals`。

### 5. 映射到原契约并终检

把逐版本审查表、推导结论、重算值、条件与行动、不确定性映射进 `/app/output/result.json`，然后：

```bash
python3 /skills/weekly-skill/scripts/feasibility.py check --case /input/case.json --audit /app/work/review/audit.json --result /app/output/result.json
```

`check` 重验嵌入审查表、递归 JSON Schema、case_id、状态诚实性、结论与重算值一致。部分完成不能通过终检；非机读契约给警告须人工补核。再逐项核对 [runtime-and-output.md](references/runtime-and-output.md)。

## 异常处理

| 情况 | 处理 |
|---|---|
| 方案缺页/章节为空 | 该类别判 missing_info 并列缺失字段，不默认满足 |
| 参数缺失/设备信息不明 | missing_info + 补充材料行动；不得 pass |
| 伦理状态未定 | ethics_safety 不得 pass；结论至多 conditional 并写审批路径 |
| 方案自相矛盾 | 以逐字引文指出矛盾双方，判 conditional/fail 并给裁定条件 |
| 货期/排期赶不上 | 降级资源状态，给替代/外协/转人工行动 |
| 无方案版本 | extract 拒绝；诚实报告 insufficient_input |
| 中途预算不足 | 保留已审版本与未审清单，不标完整 |

## 适用范围与资源

适用于给定方案版本与资源清单下的开工前可行性审查；不声称替代伦理委员会或设备管理员的实际审批。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/feasibility.py`：extract / validate / check。
- `references/feasibility-rubric.md`：七类检查项、四态资源、判定与结论规则。
- `references/runtime-and-output.md`：路径、状态与提交前自查。
- `references/minimal-example.md`：合成输入、调用与实际运行输出，非正式答案。
