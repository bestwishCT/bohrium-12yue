---
name: interpret-results-anomalies
description: Interpret experimental readings into five auditable sections (trends, anomalies, ranked causes, executable recheck steps, follow-up experiments). Recomputes per-series statistics, robust-z anomalies, saturation and data issues from the raw points; every trend direction/slope and anomaly deviation must match the recomputation, every flagged anomaly must be addressed (never silently ignored), causes need verbatim evidence and a falsifiable check, and recheck steps must name a real data locator. Use for 实验结果解释、异常分析、result interpretation、anomaly investigation, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 实验结果解释与异常分析

## 目标

把一批读数、曲线与设备日志解释成五段可检查结论：结果趋势、异常点、可能原因、复核步骤、后续实验建议。每条结论回指到具体数据点、字段、阈值与版本，第二个人可按记录复算。不做数据建模外包、论文写作，不替代实验人员判断。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`。案例的原始读数、对照、重复、量程、阈值与 `output_contract` 优先于通用默认值。
2. 趋势方向与斜率、异常偏离度由脚本从原始点重算；申报值与重算不符即失败。不得把读数复述当趋势，不得把正常波动标成异常。
3. 每个被脚本标记的异常点（robust-z 越阈或饱和）都必须在 anomalies 中被处理；静默忽略即失败。未解释的异常必须列入 unexplained 并有后续实验。
4. 原因候选必须有逐字案例证据、排除证据、相关≠因果风险说明与可证伪检验；复核步骤必须指向真实数据定位（series/point/batch/log），"检查数据质量"这类空话被拒绝。
5. 数据问题（缺失值、重复不足、单位不一致）由脚本计算并必须在 data_issues 中逐条 surfaced，不得隐藏。
6. 不得编造读数、原因、重复或基准分数。`/app/output/result.json` 含正确 `case_id` 与原契约全部字段；中间文件放 `/app/work`，尽早保存诚实部分结果。

## 执行流程

### 1. 重算统计与异常

```bash
python3 /skills/weekly-skill/scripts/interpret.py stats --case /input/case.json --out /app/work/interpret/stats.json
```

脚本仅依赖 Python 3.9+ 标准库。逐序列输出：n、均值、标准差、中位数、MAD、方法（robust_z / z_score / none）、最小二乘斜率与方向、逐点 z、越阈异常点、饱和点（对照 instrument.range）、缺失值、单位不一致、重复不足组，以及汇总 data_issues。无测量序列时拒绝：诚实报告 insufficient_input。

案例字段名不同则先映射成期望结构并记录到 `/app/work/interpret/mapping.md`，见 [minimal-example.md](references/minimal-example.md)。

### 2. 先保存可恢复的部分结果

按原契约创建 `/app/output/result.json` 骨架（正确 case_id、部分状态、已算统计与限制），随后增量更新。

### 3. 填写五段解释

阅读 [interpretation-rubric.md](references/interpretation-rubric.md)，写 `/app/work/interpret/interpretation.json`：

- `trends[]`：每个序列一条，direction（increasing/decreasing/flat）与 slope 必须与重算一致，basis_points 引 ≥2 个真实点，statement 非空。
- `anomalies[]`：每个标记点一条，deviation=|z|（与重算相符）、method 与 threshold 与重算一致、comparison_basis 非空；explanation_status=explained 须引原因，unexplained 须列入 unexplained。
- `causes[]`：按证据强度排 rank（唯一正整数），hypothesis、逐字 supporting_evidence、excluding_evidence、correlation_causation_risk、testable_check 齐全。
- `recheck_steps[]`：action/purpose 非空，target 必须含真实数据定位标识。
- `followups[]`：有原因或未解释异常时必须有；change/expected_discrimination 非空，addresses 指向真实原因或标记点。
- `data_issues[]`：逐条覆盖脚本算出的 (series_id, issue, object_id)；`unexplained[]`、`uncertainty[]` 如实填写。

### 4. 机械校验

```bash
python3 /skills/weekly-skill/scripts/interpret.py validate --case /input/case.json --interpretation /app/work/interpret/interpretation.json --out /app/work/interpret/audit.json
```

脚本重算统计（不信任中间文件），核对趋势覆盖与方向/斜率、异常成员与偏离度、标记点全处理、原因证据与可证伪性、复核定位、后续指向、数据问题覆盖。失败修真实问题，不绕过校验。

### 5. 映射到原契约并终检

把五段解释、flagged_total、数据问题与不确定性映射进 `/app/output/result.json`，然后：

```bash
python3 /skills/weekly-skill/scripts/interpret.py check --case /input/case.json --audit /app/work/interpret/audit.json --result /app/output/result.json
```

`check` 重验嵌入解释、递归 JSON Schema、case_id、状态诚实性、flagged_total 与重算一致。部分完成不能通过终检；非机读契约给警告须人工补核。再逐项核对 [runtime-and-output.md](references/runtime-and-output.md)。

## 异常处理

| 情况 | 处理 |
|---|---|
| 数据缺失/单位不一致 | 计入 data_issues 并 surfaced；不用缺失值编造趋势 |
| 重复数不足 | 标 insufficient_replicates；结论附不确定性，不假装可估方差 |
| 对照缺失 | 在 comparison_basis 与 uncertainty 中说明，不虚构对照 |
| 读数超量程/饱和 | 标 saturated 并必须处理；不得当正常值 |
| 结论互相冲突 | 以重算为准修正；无法裁定时列 unexplained 与后续实验 |
| 无测量序列 | stats 拒绝；诚实报告 insufficient_input |
| 中途预算不足 | 保留已校验部分与未完成序列清单，不标完整 |

## 适用范围与资源

适用于表格读数、曲线与多批次数据的趋势/异常/原因/复核/后续解释；不声称替代领域专家对因果的最终裁定。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/interpret.py`：stats / validate / check。
- `references/interpretation-rubric.md`：五段定义、阈值与判定规则。
- `references/runtime-and-output.md`：路径、状态与提交前自查。
- `references/minimal-example.md`：合成输入、调用与实际运行输出，非正式答案。
