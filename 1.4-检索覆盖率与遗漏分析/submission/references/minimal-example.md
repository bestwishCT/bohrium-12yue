# 最小调用示例（合成示意，非正式案例答案）

以下输入、调用与输出全部为本地合成示意，已在提交前用本 Skill 脚本实际运行验证；不冒充任何正式案例结果。

## 输入（示意 case.json）

```json
{
  "case_id": "synthetic-example-only",
  "reference_set": [
    {"ref_id": "REF1", "title": "Perovskite stability under humidity", "doi": "10.1000/ref.001", "year": 2021, "authors": ["Wei Zhang"], "inclusion_reason": "cited by target review"},
    {"ref_id": "REF2", "title": "Encapsulation strategies for perovskite modules", "year": 2020, "authors": ["Maria Gomez"], "inclusion_reason": "expert checklist"}
  ],
  "search_runs": [
    {"run_id": "Q1", "phase": "baseline", "source": "crossref", "query": "perovskite stability", "fields": ["title"], "records": [
      {"title": "Perovskite stability under humidity", "doi": "10.1000/ref.001", "year": 2021, "authors": ["Wei Zhang"]}
    ]}
  ]
}
```

## 调用

```bash
python3 /skills/weekly-skill/scripts/coverage.py extract --case /input/case.json --out /app/work/coverage
# 核对参考集与运行后置 inventory_verified=true；将 hitmatrix.template.json 复制为 hits.json：
```

```json
{
  "entries": [
    {"ref_id": "REF1", "status": "hit", "matched": {"run_id": "Q1", "record_id": "Q1#001", "method": "doi_exact"}, "miss": null, "exclusion_reason": ""},
    {"ref_id": "REF2", "status": "miss", "matched": null, "exclusion_reason": "", "miss": {"category": "synonym_gap", "examined_runs": ["Q1"], "evidence": [{"run_id": "Q1", "aspect": "query", "quote": "perovskite stability"}], "explanation": "Q1 only uses 'stability'; REF2 is about encapsulation, a synonym family the query never covers"}}
  ],
  "stop_rule": {"reason": "one synonym-family supplement planned; residual miss documented", "residual_miss_count": 1}
}
```

```bash
python3 /skills/weekly-skill/scripts/coverage.py assess --inventory /app/work/coverage/inventory.json --hits /app/work/coverage/hits.json --out /app/work/coverage/coverage.json
python3 /skills/weekly-skill/scripts/coverage.py check --inventory /app/work/coverage/inventory.json --coverage /app/work/coverage/coverage.json --result /app/output/result.json
```

## 示意输出（coverage.json 节选，实际运行产生）

```json
{
  "denominator": {"reference_total": 2, "excluded": 0, "eligible": 2},
  "coverage": {"hit_count": 1, "miss_count": 1, "coverage_rate": 0.5, "miss_rate": 0.5},
  "miss_categories": {"synonym_gap": 1},
  "supplement": {"supplement_runs": [], "new_hits": [], "per_run_gain": {}, "no_gain_runs": []}
}
```

实际输出还包含冻结哈希、分母政策、逐条 per_reference（含 matched/miss 证据）、stop_rule 与不确定性。`/app/output/result.json` 须按当前案例 `output_contract` 映射这些内容。
