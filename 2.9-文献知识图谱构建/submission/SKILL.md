---
name: literature-kg-evidence-query
description: Build an evidence-bound knowledge graph from multiple papers with JATS paragraph locators, controlled node/edge types, grounded relations, cross-paper alias merge basis, no-merge conflict records, and at least three re-executable queries with per-paper evidence separation. Use for 文献知识图谱、实体关系抽取、别名归一、来源绑定、图谱查询、增量更新, and tasks providing corpus-manifest.json plus primary/secondary material files, requiring /app/output/result.json.
---

# 文献知识图谱构建：证据绑定 + 跨篇对齐 + 真实查询

## 目标与边界

把两篇（或多篇）真实论文转成带证据的节点与边，支持可复核查询。位置用组织方 JATS 段落 ID，本包无 PDF 页码，不得把自建页面号称原 PDF 页。相同通用术语不代表相同物理样品/模型实例/数据集；不同论文的条件、样本与数值结果不得合成一个结论。

## 不可违反的约定

1. 先读 `corpus-manifest.json`、`material.json`、primary/secondary-material.json 与 `/input/task.md`（实际路径以输入声明为准）。根 DOI/title/authors 属于第一篇，不得套到第二篇。
2. 每个节点/边的证据 = 独立 source_id + paragraph_id + 逐字短引；段落必须属于所标来源；禁止 page 字段。
3. 关系必须有证据支撑：至少一条证据引文**同时**提到两端实体（共现 ≠ 证据）；indirect 边必须写 conditions/依据。
4. 跨篇同一概念合并必须给 merge_basis：每个涉及的来源各至少一条含该概念名的逐字引文；不同对象/条件冲突记入 no_merge_conflicts，不强并。
5. 至少 3 个真实执行的查询；check 会重跑查询并比对结果，手写答案拒绝。
6. 每篇输入文档要么贡献节点，要么在 document_gaps 声明原因；`/app/output/result.json` 含正确 `case_id` 与契约全部字段；中间文件在 `/app/work`。

## 类型词表

- 节点：researcher / material / method / task / metric / finding。
- 边：uses / compares / outperforms / supports / contradicts / measures / part_of；方向 source → target；strength direct/indirect。

## 执行流程

### 1. 建索引

```bash
python3 /skills/weekly-skill/scripts/kg.py init --manifest /input/corpus-manifest.json --materials-dir /input --out /app/work
```

产出 index.json（各来源元数据+段落全文）与 graph.template.json。材料文件 source_id 与 manifest 不符会拒绝。

### 2. 抽取节点与边（graph.json）

逐段阅读，抽取真实出现的科研对象：mentions 带逐字短引；别名（缩写/大小写/全称）列 aliases。跨篇候选同一概念：先找各篇含该名的引文作 merge_basis，再合并为一个节点；同名但不同样品/条件 → 保持独立节点并写 no_merge_conflicts（reason + 双方证据）。边只建有证据的关系，格式见 [schema.md](references/schema.md)。行内公式被线性化的部分不推断数值。

### 3. 真实查询

```bash
python3 /skills/weekly-skill/scripts/kg.py query --index /app/work/index.json --graph /app/work/graph.json --queries /app/work/queries.json --out /app/work/query-results.json
```

queries.json 至少 3 条，kind ∈ entity / neighbors / concept_across_papers。entity 按 label/alias 精确解析（歧义/未找到如实 found:false）；neighbors 返回带证据与方向的边；concept_across_papers 按来源分组返回引文，**不跨篇池化**。

### 4. 门禁与结果

```bash
python3 /skills/weekly-skill/scripts/kg.py check --index /app/work/index.json --graph /app/work/graph.json --queries /app/work/queries.json --query-results /app/work/query-results.json --result /app/output/result.json
```

拒绝：伪造引文、跨来源坏指针、page 定位、悬空边端点、关系无共同证据、跨篇合并缺 basis、手写查询结果、查询不足 3、来源静默缺席、契约缺字段。result.json 组装：节点/边统计、合并与冲突记录、查询清单与结果引用、document_gaps、uncertainty、状态。图谱文件（graph.json）作为可复用交付放 `/app/output/`（确认契约允许）。

## 异常处理

| 情况 | 处理 |
|---|---|
| 文献缺失/解析失败 | document_gaps 声明，状态 partial |
| 实体同名歧义 | 查询返回 ambiguous，不自动合并 |
| 关系证据冲突 | contradicts 边 + 双方证据，或 no_merge_conflicts |
| 查询无结果 | found:false + 原因，不造节点 |
| 只存在同篇多格式 | 不算跨篇证据，merge_basis 必须来自不同 source_id |
| 空语料 | 合法空图 + 诚实状态 |

## 资源

- `scripts/kg.py`：init / query / check，Python 3.9+ 标准库，确定性。
- `references/schema.md`：节点/边/查询格式、合并判据、证据强度口径。
- `references/minimal-example.md`：合成最小示例（非正式答案）。
