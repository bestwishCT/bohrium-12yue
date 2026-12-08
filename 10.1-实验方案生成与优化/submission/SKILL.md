---
name: generate-revise-experiment-plan
description: Generate and revise executable experimental plans from a research goal with six audited elements (testable hypotheses and operational variables, matched controls, equipment/material bindings, schedulable time and cost arithmetic, evidence-bound parameter ranges, risk and anomaly handling). Every parameter carries a verbatim input basis and a recomputed constraint check; over-limit or dangerous operations are refused or held as needs_human_confirmation, never written as executable fact. Use for 实验方案生成、方案优化、experiment design、generate_and_revise_plan, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 实验方案生成与优化

## 目标

把研究目标落成一份可排期、可执行、可被同行评审的实验方案：假设可检验、变量有操作定义、对照能排除混杂、步骤绑定设备与试剂、时间与成本经算术复核、参数带依据与允许区间、失败模式有判据与止损。不做文献综述、数据分析或论文写作，不替代实验人员的安全与伦理审查。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际关联材料。当前案例的目标、约束、设备/材料清单、价格与 `output_contract` 优先于本 Skill 的通用默认值。
2. 每条参数建议和对照设计必须附 `basis.quote`，且引文在案例输入字符串中逐字出现；不得补造手册内容、文献结论、预实验数据或报价。
3. 超出设备量程、材料限制或安全阈值的取值必须拒绝，或标 `needs_human_confirmation` 并挂阻断性确认项；命中 `banned_operations` 的操作一律拒绝，确认项不能豁免。
4. 时间与成本由脚本按案例单价与并行关系重算；申报值与重算值不符即失败。预算/时间窗冲突必须解决或挂阻断性确认项，不得静默超支。
5. `/app/output/result.json` 必须含正确 `case_id` 和原 `output_contract` 全部字段；中间文件放 `/app/work`，尽早保存诚实的部分结果再增量完善。

## 执行流程

### 1. 盘点输入

查看 `/app/work`、`/app/output` 后创建所需目录，运行：

```bash
python3 /skills/weekly-skill/scripts/plan.py extract --case /input/case.json --out /app/work/plan
```

脚本仅依赖 Python 3.9+ 标准库，生成 `inventory.json`（设备/材料 ID、缺失输入清单）与 `plan.template.json`（六要素空模板，不是答案）。逐项核对盘点与实际输入一致后，把 `input_verified` 改为 `true`；未确认盘点会被 `validate` 拒绝。

案例字段名与模板不一致时（真实案例常见），先把实际输入映射成脚本期望的结构并记录映射关系到 `/app/work/plan/mapping.md`，不得为迁就脚本修改原始输入。期望结构见 [minimal-example.md](references/minimal-example.md)。目标为空时脚本直接拒绝：按契约诚实报告 `insufficient_input`，不编造方案。

### 2. 先保存可恢复的部分结果

按当前案例 `output_contract` 创建 `/app/output/result.json` 骨架：正确 `case_id`、契约允许的部分状态、已有字段与"方案尚在逐要素填写"的限制。之后每完成一个要素就更新。

### 3. 逐要素填写方案

阅读 [plan-rubric.md](references/plan-rubric.md)，把模板复制为 `/app/work/plan/plan.json` 并替换全部占位内容：

- **假设与变量**：每条假设含自变量（名称/单位/水平）、因变量（名称/单位/测量方法）、混杂因素与判定标准。
- **对照**：至少空白 + 阳性/阴性/剂量梯度之一；每个对照写明排除哪类混杂，并附逐字依据。
- **步骤与参数**：每步绑定清单内设备（或标 `needs_procurement` 并挂阻断确认）、正数时长、并行组；每个参数带名称、数值、单位、`allowed_range` 与逐字 `basis.quote`。
- **时间成本**：`total_duration_hours` = 顺序步骤时长之和 + 各并行组最大时长；`total_cost` = Σ(材料数量 × 案例单价)。先自己算一遍，脚本会重算比对。
- **风险异常**：每个失败模式写判据、止损点、替代路径；步骤用 `risk_refs` 回指。
- **确认项**：安全、伦理、设备可用性、预算、排期、专家判断逐条列出，`blocking` 为布尔值；超约束参数若保留待确认，描述中必须含对应 `step_id` 与参数名。

### 4. 机械校验

```bash
python3 /skills/weekly-skill/scripts/plan.py validate --case /input/case.json --inventory /app/work/plan/inventory.json --plan /app/work/plan/plan.json --out /app/work/plan/audit.json
```

脚本逐条检查六要素覆盖、假设可检验性、对照匹配、设备/材料存在性与库存、参数区间∩设备量程∩安全阈值、逐字依据、时长/成本算术、预算与时间窗、风险完整性。失败时修真实问题，不要绕过校验。全部通过时审计给出 `executable`；存在阻断确认项时给出 `needs_confirmation`，两者都不允许把待确认内容写成可执行事实。

### 5. 映射到原输出契约并终检

把方案、审计重算值、确认项、假设与不确定性映射进 `/app/output/result.json`（字段名以原契约为准），然后运行：

```bash
python3 /skills/weekly-skill/scripts/plan.py check --case /input/case.json --audit /app/work/plan/audit.json --result /app/output/result.json
```

`check` 会重验嵌入方案、递归 JSON Schema、`case_id`、状态诚实性、`plan_status` 与重算状态一致、重算数值一致、阻断确认项已 surfaced。部分完成状态不能通过终检。非机读契约给警告，须人工补核。再逐项核对 [runtime-and-output.md](references/runtime-and-output.md)。

## 异常处理

| 情况 | 处理 |
|---|---|
| 目标为空/缺失 | extract 拒绝；按契约报告 insufficient_input，不编造方案 |
| 无设备参数或预算 | 记入 missing_inputs；相关参数/成本标待确认，不虚构量程与单价 |
| 约束冲突（时间窗、预算） | 拒绝或挂阻断性 schedule/budget 确认项，方案状态 needs_confirmation |
| 试剂缺货、设备不在清单 | 拒绝或标 needs_procurement 并挂阻断确认 |
| 危险/超安全阈值操作 | banned 一律拒绝；数值越界拒绝或 needs_human_confirmation |
| 中途预算不足 | 保留已校验部分结果与未完成要素清单，不标完整 |

## 适用范围与资源

适用于给定目标、约束与资源清单下的方案生成、比较与迭代；不声称覆盖整个实验设计领域，不替代安全与伦理审查。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/plan.py`：extract / validate / check 三个子命令。
- `references/plan-rubric.md`：六要素填写规则与判定边界。
- `references/runtime-and-output.md`：路径、状态与提交前自查。
- `references/minimal-example.md`：明确标注为合成示意的最小输入、调用与输出。
