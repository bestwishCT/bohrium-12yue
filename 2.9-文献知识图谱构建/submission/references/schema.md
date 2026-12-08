# 图谱 schema 与对齐判据

## graph.json

```json
{
  "nodes": [{
    "node_id": "N1", "type": "material", "label": "biochar A", "aliases": ["Biochar A"],
    "mentions": [{"source_id": "primary", "paragraph_id": "p2", "quote": "Biochar A was used for methylene blue adsorption"}],
    "merge_basis": [{"source_id": "primary", "paragraph_id": "p1", "quote": "biochar A from rice husk"},
                    {"source_id": "secondary", "paragraph_id": "s1", "quote": "Biochar A (rice husk derived)"}]
  }],
  "edges": [{
    "edge_id": "E1", "type": "uses", "source": "N3", "target": "N1",
    "conditions": null, "strength": "direct",
    "evidence": [{"source_id": "primary", "paragraph_id": "p2", "quote": "Biochar A was used for methylene blue adsorption"}]
  }],
  "no_merge_conflicts": [{
    "labels": ["biochar A (primary sample)", "biochar A (secondary sample)"],
    "reason": "同名通用材料但不同物理样品与反应器；数值结果不得池化",
    "evidence": [{"source_id": "primary", "paragraph_id": "p2", "quote": "reached 12.5 mg/g at pH 7"},
                 {"source_id": "secondary", "paragraph_id": "s2", "quote": "The adsorption capacity for lead was 8.0 mg/g"}]
  }]
}
```

## 硬规则（check 编码）

- 定位三元组：source_id 必须在 manifest；paragraph_id 必须属于该 source；quote 逐字属于该段落；禁止 page 字段（本包无 PDF 页码）。
- 节点 mention 的引文必须含 label 或某个 alias（忽略大小写）——实体必须真实出现在原文。
- mentions 跨 ≥2 来源 → merge_basis 必填，且每个涉及来源至少一条含概念名的逐字引文。
- 边端点必须存在且非自环；至少一条证据引文同时含两端名称（关系落地的最小证据）；indirect 必须写 conditions。
- 综述转述/推测不得标 direct；作者自述与他人转述在 conditions/notes 区分。

## queries.json 与查询语义

```json
{"queries": [{"query_id": "Q1", "kind": "entity", "target": "biochar A"}]}
```

- entity：label/alias 精确匹配（casefold）；多匹配 → found:false + ambiguous；无匹配 → found:false + 原因。
- neighbors：返回触碰该节点的全部边（方向、条件、证据、强度）。
- concept_across_papers：按 source_id 分组返回 mentions；明确不池化条件/样本/数值。
- ≥3 条；check 重跑并逐字比对结果，手写结果拒绝。

## 增量更新口径

新论文加入：重建 index 后追加节点/边，保留既有 node_id；新别名先走 merge_basis 判据，不满足则独立节点 + no_merge_conflicts。导出 graph.json 为可读交付，编号稳定可 diff。
