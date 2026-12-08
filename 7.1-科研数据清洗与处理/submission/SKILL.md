---
name: audit-clean-research-tables
description: Clean published research data tables with field-level rules, full original-to-new change logging, reversible unit conversion, real-key deduplication, outlier flagging and a quality report whose numbers are recomputed from the cleaned table. Never imputes missing or invalid source values. Use for 科研数据清洗、数据清洗与处理、缺失值/异常值/重复记录处理、单位换算、编码与日期格式修复、数据质量报告, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 科研数据清洗与处理（可审计清洗）

## 目标与边界

对给定的科研表格（已发表聚合表的转录、仪器导出宽表等）完成五类处理：缺失值标记、异常值标记、重复记录识别、格式与单位转换、数据质量报告。每个改动都有「原值 → 新值 + 规则 + 理由」记录，报告数字由清洗结果重新计算。

**硬性边界（本题修订版约定）：不得对缺失或无效源值做任何填补（imputation），不得推断总体统计量。** 缺失只能被标记为缺失；异常值默认只标记不删除；删除行仅允许通过显式声明主键的去重规则。不做统计建模、假设检验、图表美化或论文写作。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际材料：数据字典、字段语义、每指标单位/QC 规则、清洗工单（workorder）。任务给定的规则优先于本 Skill 的默认值。
2. 原始输入只读。原始快照、清洗表、变更日志、报告全部落在输出目录，任何人可逐字段复算。
3. 不得静默改数：清洗表与原始表之间的每一处差异必须对应一条变更记录；每一处缺失必须保持缺失。
4. `/app/output/result.json` 必须含正确 `case_id` 和原 `output_contract` 的全部字段，保持字段名、类型、枚举与嵌套结构。
5. 中间文件放 `/app/work`，最终结果放 `/app/output`。尽早保存诚实的部分结果，再增量完善。

## 执行流程

### 1. 读取输入并落成工作文件

从 `/input/case.json`、`task.md` 与附件中确认：表格数据（CSV/JSON）、数据字典（字段类型、单位、缺失编码如 `-999`/`ND`、物理上下限）、清洗工单（目标单位、去重主键、保留策略）。把表格原样存为 `/app/work/original.csv`（或 `.json`），把字典整理为 `dictionary.json`。材料缺失时如实记录，不得凭标签补造数据。

### 2. 盘点问题（只读）

```bash
python3 /skills/weekly-skill/scripts/cleaning.py profile \
  --data /app/work/original.csv --dictionary /app/work/dictionary.json \
  --out /app/work/profile.json
```

输出字段级问题清单：各缺失编码计数、声明为数值却无法解析的值、超出物理上下限的值、按规范化主键（去空格、忽略大小写）识别的近似重复组。盘点只标记，不改数。

### 3. 把工单翻译成规则配置并执行清洗

按 [cleaning-rules.md](references/cleaning-rules.md) 编写 `/app/work/rules.json`：每列一组操作，每个操作必须写 `reason`；允许的动作只有 `to_missing`、`convert_unit`、`parse_number`、`normalize_key`、`normalize_date`、`trim_text`。`impute/fill/interpolate` 等填补类动作会被脚本直接拒绝。去重必须声明真实主键 `dedupe.key` 与保留策略；异常值用 `outlier_flags` 声明上下限，只标记。

```bash
python3 /skills/weekly-skill/scripts/cleaning.py clean \
  --data /app/work/original.csv --rules /app/work/rules.json --out /app/work/clean
```

产出：`cleaned.csv`、`changes.json`（逐格原值→新值+理由）、`removed_rows.json`（去重删除及保留依据）、`flags.json`（异常标记）、`report.json`（数字由结果表重算）、`original.csv` 快照。单位换算必须显式写 `from/to/factor`（如 1 mg/L = 1000 µg/L，factor=1000），换算只作用于可解析数值，缺失与不可解析值原样保留并记录跳过原因。

### 4. 独立复核（交付门禁）

```bash
python3 /skills/weekly-skill/scripts/cleaning.py check \
  --original /app/work/original.csv --cleaned /app/work/clean/cleaned.csv \
  --changes /app/work/clean/changes.json --removed /app/work/clean/removed_rows.json \
  --flags /app/work/clean/flags.json --rules /app/work/rules.json \
  --report /app/work/clean/report.json
```

`check` 会从原始表+规则确定性重算清洗结果，并逐项验证：变更日志与重算一致；每条记录的原值与原始表逐字一致；缺失格没有被凭空补造；单位换算满足 新值 = 原值 × factor（可逆性）；行覆盖 = 原始行数 − 已记录去重删除数；列集合不变；报告每个数字与结果表重算值一致。任何一项失败都退出非零，必须修根因，不得绕过。

### 5. 映射到输出契约

把清洗表、变更日志、报告与异常说明映射进 `/app/output/result.json`（正确 `case_id` + 原 `output_contract` 全部字段），清洗表与日志作为可编辑产物一并放入 `/app/output`。结果中如实记录：处理规则版本、每类问题的数量、无法处理的值（不可解析、单位不明、主键冲突）及需人工确认的条目。参见 [runtime-and-output.md](references/runtime-and-output.md)。

## 异常处理

| 情况 | 处理 |
|---|---|
| 空表/全列缺失 | 输出合法空结果与零计数报告，状态诚实，不制造数据 |
| 缺失编码不明（如 -999 未在字典声明） | 不擅自当作缺失或删除；列入待人工确认清单 |
| 单位不明或换算因子无依据 | 跳过换算并记录原因，不猜因子 |
| 主键冲突（同键不同值） | 保留全部行并标记冲突，交人工裁定，不静默合并 |
| 编码乱码/文件损坏 | 记录真实错误与受影响范围，输出部分结果并声明限制 |
| 规则引用不存在的列 | 脚本拒绝执行；修正规则而不是改数据迁就脚本 |

## 适用范围与资源

适用于结构已知的科研表格清洗与质量报告；不适用于统计推断、总体参数估计、缺失值填补或图像/文档解析。

- Python 3.9+ 标准库，无第三方依赖、无网络、确定性输出。
- `scripts/cleaning.py`：`profile` / `clean` / `check` 三个子命令。
- `references/cleaning-rules.md`：规则配置语法、动作语义、单位换算与去重约定。
- `references/runtime-and-output.md`：运行路径、输出契约映射与提交前自查。
- `references/minimal-example.md`：明确标注为合成示意的最小输入、调用与输出。