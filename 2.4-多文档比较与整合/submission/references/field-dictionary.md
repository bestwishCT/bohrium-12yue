# 字段字典与可比性判据

## 单元格结构（matrix.json）

```json
{"cells": [
  {"field_id": "removal_efficiency", "source_document_id": "D1",
   "status": "reported", "value": 92, "unit": "%",
   "paragraph_id": "D1-P02", "quote": "removal efficiency reached 92% after 60 min",
   "notes": "60 min 时点；原文口径"}
]}
```

- 覆盖 = fields × documents 的笛卡尔积，一格不多一格不少。
- reported：value 非空；quote 逐字属于所标文档的所标段落；value 的字符串形式必须出现在 quote 中；数值必须带 unit。
- unreported：value/unit/quote/paragraph_id 全 null。原文未报告 ≠ 0，≠ 默认值。
- 字段定义以工单 fields[].definition 为准；本字典只给通用取值规则。

## 通用字段组（工单未定义时的建议）

| 字段组 | 示例字段 | 取值规则 |
|---|---|---|
| 对象 | material, pollutant, organism | 逐字名称，别名在 notes 记录 |
| 数据 | dataset, sample_size, split | 版本/划分照抄，缺省 unreported |
| 方法 | method, baseline, instrument | 方法名+关键设置 |
| 条件 | temperature, pH, duration, budget | 数值+单位；区间保留区间 |
| 指标 | metric, value, unit | 指标口径随值记录 |
| 结论 | main_finding, direction | 原文结论句引文 |
| 局限 | limitation | 作者自述；未报告 unreported |

## 六维可比性（quantitative 的前置门禁）

| 维度 | 可比判据 | 常见不可比情形 |
|---|---|---|
| task | 同一任务/目标问题 | 降解 vs 吸附；分类 vs 回归 |
| metric | 同一指标定义与统计口径 | 去除率 vs 速率常数；均值 vs 最优值 |
| units | 同量纲同单位（或可精确换算且记录公式） | % vs 分数；mg/L vs ppm 需密度前提 |
| material | 同一材料/样品体系 | 不同晶型、掺杂、批次 |
| pollutant | 同一目标物/数据集 | 不同染料、不同底物浓度 |
| budget | 资源/成本约束同档 | 光照功率、投加量、时长差异 |

每维：`{"comparable": bool, "basis": [{source_document_id, paragraph_id, quote}], "note": "不可比时必填"}`。basis 引文必须逐字可定位。任一维 false → 该组只能 qualitative；不得把不同数据集/染料池化。

## 冲突条目

```json
{"conflict_id": "C1", "field_id": "...", "document_ids": ["D1", "D2"],
 "attribution": "差异归因：样本/方法/条件/指标口径，或如实写无法归因",
 "evidence": [{"source_document_id": "D1", "paragraph_id": "...", "quote": "..."},
              {"source_document_id": "D2", "paragraph_id": "...", "quote": "..."}]}
```

每篇涉事文档至少一条逐字证据；归因必须具体，不接受"结果不同"这类空话。
