---
name: topic-novelty-feasibility-assessment
description: Assess a research topic before committing to it - turn a vague idea into a falsifiable problem definition, build a task/method/data/evaluation/conclusion comparison matrix against real prior work, judge each novelty claim as covered/partial/novel-within-snapshot/undetermined with verbatim covering evidence, and give premise-bound feasibility verdicts where every premise is supported by a quote or explicitly marked assumed/unknown. Use for 科研选题、创新性评估、新颖性判定、可行性判断、已有工作比较、novelty assessment、topic evaluation, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 科研选题与创新性评估：可检验问题、覆盖判定与带前提的可行性

## 目标

在立项/投稿前回答四个连在一起的问题：问题怎么表述才可检验、别人做到哪一步、自己的增量在哪里、现有条件能不能做成。每项判断回链到具体文献的逐字原文或明确标为假设；不把"检索不到"说成"尚无人研究"，不把旧方法当新方法，不把场景迁移说成理论创新，可行性不只给一句"技术路线可行"。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际关联材料；当前案例的设想、来源范围与 `output_contract` 优先。
2. 只引用真实输入中的连续原文；不得补造文献、实验结果、数据可得性或基准分数。
3. 每个来源要么进入比较矩阵，要么在 `unused_sources` 写明理由；不得静默漏项。
4. 新颖性结论只在快照范围内成立：`novel_within_snapshot` 必须逐条对比最近工作并写边界；绝对化首创断言被脚本拒绝。
5. 可行性前提三态：`supported`（有逐字证据）/`assumed`（显式假设）/`unknown`（未知）。有假设不得给无条件 feasible；有未知只能 undetermined 或 feasible_with_conditions。
6. `/app/output/result.json` 含正确 `case_id` 与原 `output_contract` 全部字段；中间文件放 `/app/work`，最终结果放 `/app/output`，尽早保存诚实部分结果。

## 执行流程

### 1. 盘点来源

```bash
python3 /skills/weekly-skill/scripts/novelty_assessment.py extract --case /input/case.json --out /app/work/novelty
```

生成 `/app/work/novelty/inventory.json`。逐条核对 `sources_path`、全部 ID 与总数后设 `sources_verified=true`；定位错误传 `--sources-path` 或手工建同结构盘点。未确认盘点被拒绝。同时按契约创建结果骨架。

### 2. 四项评估

阅读 [assessment-rubric.md](references/assessment-rubric.md)，写 `/app/work/novelty/assessment.json`：

- `problem_definition`：`object、variables、baseline、expected_outcome、falsifiable_condition、statement` 六项齐全，形成可检验、可证伪的问题陈述。
- `comparison`：每个相关来源一条，`dimensions` 覆盖 `task/method/data/evaluation/conclusion`（缺失写"原文未报告"），`comparable` 布尔 + `reason`（不可比也要说明原因），至少一条逐字证据。
- `novelty_claims`：每条写 `type`（method/data/application_transfer/conclusion_correction）与 `verdict`：
  - `covered/partial`：`covered_by` 逐字证据指出哪篇哪段已覆盖，`boundary` 写清覆盖范围。
  - `novel_within_snapshot`：`nearest_work_ids` 必须都在比较矩阵中，`boundary` 写清与最近工作的差异。
  - `undetermined`：写明缺什么证据。
- `feasibility`：`premises`（数据、算力、实验条件、时间窗口、人员能力等）逐条标三态；`verdict` 受前提状态约束；条件可行必须列 `conditions`，正面结论必须列 `risks`；`rationale` 说明推理。
- `conflicts`：相反结论并列登记（≥2 个不同来源的逐字证据），写 `resolved/unresolved` 与取舍。
- `unused_sources`：其余来源写明不相关/重复/信息不足的理由。

### 3. 机械校验

```bash
python3 /skills/weekly-skill/scripts/novelty_assessment.py assess --inventory /app/work/novelty/inventory.json --assessment /app/work/novelty/assessment.json --out /app/work/novelty/audit.json
```

脚本拒绝：问题定义缺项、编造文献、非逐字引文、来源漏项、covered 无覆盖证据、快照新颖无最近工作、绝对化断言、supported 前提无证据、假设/未知前提配无条件可行、条件可行无 conditions、正面结论无 risks、单来源冲突。修真实判断，不绕校验。

### 4. 映射契约并终检

把审计映射到 `/app/output/result.json`（标准结构：`case_id、status、scope_statement、problem_definition、comparison_matrix、novelty_claims、feasibility、conflicts、unused_sources、uncertainty`）。新颖性条目内嵌逐字引文（covered_by 或最近工作引文 `nearest_work_quotes`）；supported 前提保留证据引文。然后：

```bash
python3 /skills/weekly-skill/scripts/novelty_assessment.py check --inventory /app/work/novelty/inventory.json --audit /app/work/novelty/audit.json --result /app/output/result.json
```

再逐项核对 [runtime-and-output.md](references/runtime-and-output.md)。`check` 重验：问题定义六项、比较矩阵/论断/前提/冲突 ID 与审计一致、verdict 与前提状态一致、逐字回链、假设不得在结果中升级为 supported、来源可追溯、递归 JSON Schema、诚实状态。非标准契约给出警告，须人工补核。

## 异常处理

| 情况 | 处理 |
|---|---|
| 来源为空 | 比较与冲突为空；新颖性只能 undetermined；前提只能 assumed/unknown，不制造文献 |
| 文献过少 | 如实说明证据不足；最近工作缺失时新颖性判 undetermined |
| 检索为空 | 记录真实空返回；不得推出"尚无人研究" |
| 证据冲突 | conflicts 并列双方并说明取舍，不只报告支持性证据 |
| 接口异常/权限不足 | 记录实际错误与受影响部分，保持部分完成 |
| 预算不足 | 保留已校验部分结果与未完成清单，不标为完整 |

## 适用范围与资源

适用于给定有限文献快照上的选题评估辅助；不替代同行评议、查新机构结论或真实实验验证，不声称全局新颖性。

- Python 3.9+ 标准库，无网络、无第三方依赖，输出确定性。
- `scripts/novelty_assessment.py`：`extract / assess / check`。
- `references/assessment-rubric.md`：问题定义、比较维度、新颖性判定锚点、可行性前提规则。
- `references/runtime-and-output.md`：路径、状态、契约与自查。
- `references/minimal-example.md`：合成示意最小示例，非正式答案。
