---
name: cross-paper-comparison-matrix
description: Build a common-field comparison matrix across multiple research papers with exact source_document_id/paragraph_id verbatim evidence, unreported honesty, six-dimension comparability gating (task/metric/units/material/pollutant/budget) before quantitative synthesis, and conflict attribution. Use for 多文档比较、论文对比表、方法矩阵、结论冲突归因、跨文档证据整合, and tasks providing /input/comparison-workorder.json plus corpus documents, requiring /app/output/result.json.
---

# 多文档比较与整合：统一字段 + 逐格证据 + 可比性门禁

## 目标与边界

把同一研究问题下的多篇论文落到同一套字段定义上，交付可逐格对照、可复算的比较矩阵与整合结论。单篇综述不满足本题；不同数据集、染料、口径不得强行合并。

## 不可违反的约定

1. 先读 `/input/comparison-workorder.json` 与全部给定语料文档（路径以工单与 environment/resources.yaml 为准），再读 `/input/task.md`。字段定义、论文集合与比较维度以工单为准。
2. 每个矩阵单元格必须绑定**精确的** `source_document_id + paragraph_id`，quote 逐字出现在该段落；值必须出现在自己的引文中；数值必须带单位（无量纲显式写 dimensionless）。
3. 未报告就是 unreported：value/quote/paragraph_id 全为 null，不得编造；unreported 数量必须如实进入结果。
4. 定量整合前必须通过六维可比性检查：task、metric、units、material、pollutant、budget。任一维不可比 → 只能 qualitative 或限定可比子集；不可比条件必须保留证据与说明，不得丢弃。
5. 冲突结论必须逐篇给证据并写归因（样本/方法/条件/指标口径）。
6. `/app/output/result.json` 含正确 `case_id` 与工单 `output_contract` 全部字段；中间文件在 `/app/work`；尽早保存诚实部分结果。

## 执行流程

### 1. 盘点工单

确认 documents（含 paragraphs）、fields（含 definition）、比较维度与输出契约。语料若为 PDF，用预装 `pdf-text-tool`（路径以 resources.yaml 为准）提取真实文本并保留段落标识；提取失败的文档显式登记，不冒充读过。

### 2. 生成矩阵模板

```bash
python3 /skills/weekly-skill/scripts/compare.py init --workorder /input/comparison-workorder.json --out /app/work
```

产出 field × document 全量单元格模板（初始全部 unreported）与 synthesis 模板。

### 3. 逐格抽取

按 [field-dictionary.md](references/field-dictionary.md) 的取值规则逐篇逐字段填写 matrix.json：reported 单元格写 value/unit/paragraph_id/quote；原文没有的保持 unreported。同一字段在不同论文口径不同时，在单元格 notes 记录口径，不擅自换算后冒充原文值。

### 4. 可比性与整合（synthesis.json）

- groups：每组 ≥2 篇论文、指明 field_id、kind（quantitative/qualitative）、六维 comparability（每维 comparable 布尔 + basis 逐字证据；不可比维另写 note）。
- quantitative 组要求六维全可比且成员单元格全部 reported；否则脚本拒绝。
- conflicts：逐篇证据 + attribution；无法归因时如实写"无法归因"并保留双方证据。

### 5. 门禁校验

```bash
python3 /skills/weekly-skill/scripts/compare.py check --workorder /input/comparison-workorder.json --matrix /app/work/matrix.json --synthesis /app/work/synthesis.json --result /app/output/result.json
```

拒绝：漏格/重复格、跨文档坏指针、伪造引文、值与引文矛盾、数值缺单位、unreported 造值、不可比仍定量合并、不可比维丢证据、单篇冒充比较、冲突缺逐篇证据、unreported_count 不符、契约缺字段、多篇输入却无任何比较组/冲突。

### 6. 组装结果

result.json：矩阵摘要（含 unreported_count）、比较组与可比性结论、冲突与归因、非可比与未报告条件全量保留、每格回指定位、uncertainty、状态。契约字段名以工单为准；完整矩阵可另存 `/app/output/comparison-matrix.json`（确认契约允许）。

## 异常处理

| 情况 | 处理 |
|---|---|
| 文档解析失败 | 该文档全部字段 unreported + 失败原因登记，状态 partial |
| 主题不相关论文 | 保留在矩阵中并标注不可比，不悄悄剔除 |
| 同一论文多版本 | 记录版本关系，比较时注明所用版本 |
| 口径/单位不一致 | units/metric 维判不可比，走 qualitative；不得字面换算冒充可比 |
| 冲突无法归因 | 如实写无法归因，保留双方逐字证据 |
| 空语料 | 合法空矩阵 + 诚实状态 |

## 资源

- `scripts/compare.py`：init / check，Python 3.9+ 标准库，确定性。
- `references/field-dictionary.md`：字段字典、取值规则、六维可比性判据。
- `references/minimal-example.md`：合成最小示例（非正式答案）。
