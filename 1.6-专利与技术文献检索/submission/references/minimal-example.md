# 最小调用示例（合成示意，非正式案例答案）

以下输入、调用与输出全部为本地合成示意，已在提交前用本 Skill 脚本实际运行验证；不冒充任何正式案例结果。号码与状态均为合成数据，不对应真实专利。

## 输入（示意 case.json）

```json
{
  "case_id": "synthetic-example-only",
  "as_of": "2025-06-01",
  "sources": [{"name": "uspto", "tier": "green", "license_note": "official public records", "query_date": "2025-05-20"}],
  "patent_records": [
    {"source": "uspto", "number": "US 10,123,456 B2", "number_type": "grant", "title": "Solid-state battery electrolyte and method", "claims": [{"claim_id": "1", "text": "A solid electrolyte comprising a garnet-type oxide and a polymer binder."}], "priority_numbers": ["US16/123456"], "legal_status": {"status": "granted", "note": "USPTO register entry: granted, maintenance fees paid"}}
  ],
  "technical_records": [],
  "queries": [{"query_id": "PQ1", "type": "number", "expression": "US10123456B2 lookup", "sources": ["uspto"]}]
}
```

## 调用

```bash
python3 /skills/weekly-skill/scripts/patents.py extract --case /input/case.json --out /app/work/patents
# 核对后置 inventory_verified=true；填写 analysis.json（节选）：
```

```json
{
  "families": [],
  "standalone": [{"record_id": "P001", "reason": "only one in-scope record with this priority"}],
  "legal_status": [{"record_id": "P001", "status": "granted", "strength": "official_record", "query_date": "2025-05-20", "evidence": {"quote": "granted, maintenance fees paid"}}],
  "claim_annotations": [{"record_id": "P001", "claim_id": "1", "summary": "claims garnet oxide + polymer binder electrolyte", "quote": "A solid electrolyte comprising a garnet-type oxide and a polymer binder."}],
  "topic_findings": [{"query_id": "PQ1", "expression": "US10123456B2 lookup", "matched": [{"record_id": "P001", "quote": "Solid-state battery electrolyte and method"}]}],
  "authorization": [{"source": "uspto", "tier": "green", "permitted_use": "official text quotable with source and query date"}],
  "manual_flags": []
}
```

```bash
python3 /skills/weekly-skill/scripts/patents.py analyze --inventory /app/work/patents/inventory.json --analysis /app/work/patents/analysis.json --out /app/work/patents/report.json
python3 /skills/weekly-skill/scripts/patents.py check --inventory /app/work/patents/inventory.json --report /app/work/patents/report.json --result /app/output/result.json
```

## 示意输出（report.json 节选，实际运行产生）

```json
{
  "number_validation": {
    "P001": {"input": "US 10,123,456 B2", "country": "US", "number": "10123456", "kind": "B2", "role": "grant", "normalized": "US10123456B2", "valid": true, "issues": []}
  },
  "legal_status": [
    {"record_id": "P001", "status": "granted", "effective_date": "", "strength": "official_record", "query_date": "2025-05-20", "staleness_days": 12, "evidence": {"quote": "granted, maintenance fees paid"}, "note": ""}
  ],
  "risk_flags": []
}
```

实际输出还包含族/standalone、权利要求标注、主题命中、技术文献、授权清单与不确定性（族口径非穷尽、状态为查询日快照）。`/app/output/result.json` 须按当前案例 `output_contract` 映射这些内容。
