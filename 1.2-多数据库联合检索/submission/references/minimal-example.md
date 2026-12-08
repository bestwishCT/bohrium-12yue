# 最小调用示例（合成示意，非正式案例答案）

以下输入、调用与输出全部为本地合成示意，已在提交前用本 Skill 脚本实际运行验证；不冒充任何正式案例结果。

## 输入（示意 case.json）

```json
{
  "case_id": "synthetic-example-only",
  "databases": [
    {"name": "crossref", "status": "ok", "query": "perovskite stability", "records": [
      {"title": "Stable perovskite cells", "authors": ["Wei Zhang"], "year": 2024, "journal": "Nature Energy", "doi": "10.1000/demo.001"}
    ]},
    {"name": "europepmc", "status": "ok", "query": "perovskite stability", "records": [
      {"title": "Stable perovskite cells", "authors": [{"family": "Zhang", "given": "Wei"}], "year": 2024, "journal": "Nat. Energy", "doi": "10.1000/demo.001"}
    ]}
  ]
}
```

## 调用

```bash
python3 /skills/weekly-skill/scripts/federation.py extract --case /input/case.json --out /app/work/federation
# 核对 inventory 与输入一致后，把 inventory_verified 置为 true；
# 将 merge.template.json 复制为 decisions.json，填写簇与冲突裁定：
```

```json
{
  "field_priority": ["crossref", "europepmc"],
  "clusters": [
    {"cluster_id": "C001", "members": ["crossref#001", "europepmc#001"], "basis": "doi_exact", "evidence": [], "notes": "same DOI"}
  ],
  "conflict_resolutions": [
    {"cluster_id": "C001", "field": "venue", "chosen_value": "Nature Energy", "rule": "source_priority", "rationale": "full journal name from priority source"}
  ]
}
```

```bash
python3 /skills/weekly-skill/scripts/federation.py merge --inventory /app/work/federation/inventory.json --decisions /app/work/federation/decisions.json --out /app/work/federation/merged.json
python3 /skills/weekly-skill/scripts/federation.py check --inventory /app/work/federation/inventory.json --merged /app/work/federation/merged.json --result /app/output/result.json
```

## 示意输出（merged.json 节选，实际运行产生）

```json
{
  "summary": {"input_records": 2, "cluster_count": 1, "duplicate_records_merged": 1, "conflicts_resolved": 1},
  "merged_records": [
    {
      "cluster_id": "C001",
      "members": ["crossref#001", "europepmc#001"],
      "basis": "doi_exact",
      "fields": {
        "venue": {
          "value": "Nature Energy",
          "status": "filled",
          "provenance": {"record_id": "crossref#001", "db": "crossref", "source_path": "$.databases[0].records[0]", "raw_key": "journal"}
        }
      }
    }
  ]
}
```

`fields` 节选只展示 venue；实际输出对 title/authors/year/venue/doi/type/url 七个字段全部给出取值或 `missing` 状态与 provenance。`/app/output/result.json` 须按当前案例 `output_contract` 映射这些内容，并保留覆盖报告与不确定性。
