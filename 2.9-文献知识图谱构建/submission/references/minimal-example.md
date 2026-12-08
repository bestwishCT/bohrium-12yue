# 最小调用示例（合成示意，非正式案例答案）

合成两篇材料：primary p2 "Biochar A was used for methylene blue adsorption and reached 12.5 mg/g at pH 7."；secondary s1 "Biochar A (rice husk derived) was tested for lead removal in a different reactor."

```bash
python3 scripts/kg.py init --manifest corpus-manifest.json --materials-dir materials/ --out work/
python3 scripts/kg.py query --index work/index.json --graph graph.json --queries queries.json --out work/query-results.json
python3 scripts/kg.py check --index work/index.json --graph graph.json --queries queries.json --query-results work/query-results.json --result result.json
```

示意节点：N1 material "biochar A"，mentions 来自两篇，merge_basis 各一条含名引文。示意查询 Q3（concept_across_papers）输出 per_source 分组：primary 与 secondary 各自的段落引文，不池化 12.5 与 8.0 两个数值。

负例示意：把 secondary 的段落 ID 挂到 primary 来源、给 mention 加 "page": 1、边证据只提到一端实体、或手写查询结果，check 都会非零退出并指出具体节点/边与原因。
