---
name: literature-data-clean-rules
description: Clean literature-extracted records with numbered rules (field mapping, locale-aware numbers, ranges, dimensional unit conversion, conservative duplicate merge, no imputation), row-level change traceability, quarantine review lists and a full recomputation gate. Use for 文献数据清洗、单位标准化、字段映射、重复检测、同义词归一、异常报告、可追溯导出, and tasks providing /input/case.json with extraction rows and requiring /app/output/result.json.
---

# 文献数据清洗与标准化：编号规则 + 行级追溯 + 重算门禁

## 目标与边界

把一批真实文献抽取记录端到端清洗成可统计数据表，同时交付行级变更记录与待人工确认清单。组织方加入的格式差异、重复抽取、缺值与未知单位都有明确身份；不同条件/来源上下文不可错并，字面换算不能替代科学冲突裁决。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md`、`environment/resources.yaml`，确认抽取记录、行身份、单位/数字区域规则与字段映射的实际输入。
2. 缺失保持 null，绝不编造；未知单位、不可解析值、未映射字段进 review 隔离区，不猜。
3. 重复合并只按可解释判定键：同 source_id + 同目标字段 + 同物质 + 同条件 + 同值 + 同单位。不同条件、不同物质、不同来源一律不合并（重复记录 ≠ 重复实验）。
4. 每个改动必须带规则编号（R01–R05）回到输入行；check 会**整体重算**并逐行比对，任何手工篡改输出都会被拒绝。
5. 存在 review 隔离行时结果不得标 complete；`/app/output/result.json` 含正确 `case_id` 与契约全部字段；中间文件在 `/app/work`。

## 规则库（详见 [rules.md](references/rules.md)）

| 规则 | 内容 | 失效/冲突处置 |
|---|---|---|
| R01 | field_map 字段映射（含大小写/空白归一） | 未映射 → review: unmapped_field |
| R02 | 按行 locale 解析数字（en-US/de-DE）；区间保留 {min,max} | 不可解析 → review: unparseable_value |
| R03 | 量纲代数单位换算（词头/复合单位/仿射温度），记录公式 | 未知单位或量纲不符 → review: unknown_or_incompatible_unit |
| R04 | 判定键完全一致才合并，保留首行并登记 merged_row_ids | 键不同 → 独立行保留 |
| R05 | 缺失 token → null，不做任何插补 | — |

优先级：R01 → R02 → R03 → R04；R05 在 R02 判定缺失时短路。规则冲突时以隔离+人工确认为准，不自动裁决科学冲突。

## 执行流程

### 1. 整理 records.json

`{case_id, output_contract, field_map: {原列名: {target_field, target_unit}}, rows: [{row_id, source_id, locator, field_raw, raw_value, raw_unit, locale, context: {substance, condition}}]}`。row_id 必须唯一；locale 按输入声明，不默认猜测。

### 2. 清洗

```bash
python3 /skills/weekly-skill/scripts/clean.py clean --records /app/work/records.json --out /app/work
```

产出 cleaned.json（可统计行）、changes.jsonl（行级变更：row_id、rule_id、before、after、formula）、review.json（隔离行+原因）、report.json（计数不变式：cleaned+merged+review=input）。

### 3. 人工处理隔离区

对 review 每行回原文（locator）确认：补映射、补单位或维持缺失。修改必须改 records/field_map 后**重跑 clean**，不得手改 cleaned 输出。

### 4. 门禁与结果

```bash
python3 /skills/weekly-skill/scripts/clean.py check --records /app/work/records.json --cleaned /app/work/cleaned.json --changes /app/work/changes.jsonl --review /app/work/review.json --result /app/output/result.json
```

check 整体重算并比对 cleaned/review/changes：伪造插补、错并、漏行、丢隔离行、非法规则号全部拒绝；每行必须被 cleaned/merged/review 恰好记账一次。result.json 组装：清洗表、报告计数、隔离清单、变更记录引用、uncertainty、状态（有隔离 → partial）。

## 异常处理

| 情况 | 处理 |
|---|---|
| 空表 | 合法空输出 + 诚实状态 |
| 单位无法识别 | review 隔离，不猜换算 |
| 同义冲突（同物多名） | context.substance 由人工归一后重跑；脚本不自动合并不同名 |
| 编码错乱/不可解析 | review: unparseable_value |
| 越界值 | 保留原值并在 uncertainty 标注（越界判定属领域规则，需人工配置） |
| 重复 row_id | 输入拒绝，先修身份 |

## 资源

- `scripts/clean.py`：clean / check，Python 3.9+ 标准库，确定性。
- `references/rules.md`：规则库、单位表、locale 口径、判定键定义。
- `references/minimal-example.md`：合成最小示例（非正式答案）。
