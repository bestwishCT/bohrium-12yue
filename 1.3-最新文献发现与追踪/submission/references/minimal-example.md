# 最小调用示例（合成示意，非正式案例答案）

以下输入、调用与输出全部为本地合成示意，已在提交前用本 Skill 脚本实际运行验证；不冒充任何正式案例结果。

## 输入（示意 case.json）

```json
{
  "case_id": "synthetic-example-only",
  "subscription": {"topic": "perovskite stability", "window": {"start": "2025-01-01T00:00:00Z", "end": "2025-01-08T00:00:00Z"}, "alert_policy": {"max_alerts": 5}},
  "previous_snapshot": {"watermark": "2025-01-01T00:00:00Z", "seen": [{"key": "10.1000/demo.001", "id_keys": ["10.1000/demo.001"], "version": 1, "year": "2024"}]},
  "current_results": [
    {"title": "Stable perovskite cells", "doi": "10.1000/demo.001", "year": 2024, "indexed_date": "2025-01-03"},
    {"title": "Humidity resilience of perovskite films", "doi": "10.1000/demo.002", "year": 2025, "indexed_date": "2025-01-04"}
  ]
}
```

## 调用

```bash
python3 /skills/weekly-skill/scripts/tracking.py extract --case /input/case.json --out /app/work/tracking
# 核对 inventory 与输入一致后置 inventory_verified=true；
# 将 relevance.template.json 复制为 relevance.json，逐条填写（示例中两条均 relevant，quote 取各自标题）：
python3 /skills/weekly-skill/scripts/tracking.py diff --inventory /app/work/tracking/inventory.json --relevance /app/work/tracking/relevance.json --out /app/work/tracking/increment.json
python3 /skills/weekly-skill/scripts/tracking.py check --inventory /app/work/tracking/inventory.json --increment /app/work/tracking/increment.json --result /app/output/result.json
```

## 示意输出（increment.json 节选，实际运行产生）

```json
{
  "summary": {"record_count": 2, "alert_count": 1, "deferred_count": 0, "new": 1, "duplicate_suppressed": 1, "version_update": 0, "late_backfill": 0, "retraction_notice": 0, "correction_notice": 0, "undated_hold": 0, "out_of_window": 0, "off_topic": 0},
  "alerts": [
    {"alert_id": "A001", "work_key": "10.1000/demo.002", "category": "new", "record_ids": ["R002"], "indexed_utc": "2025-01-04T00:00:00Z", "title": "Humidity resilience of perovskite films", "needs_review": false}
  ],
  "new_snapshot": {"watermark": "2025-01-08T00:00:00Z", "seen": [{"key": "10.1000/demo.001", "version": 1}, {"key": "10.1000/demo.002", "version": 1}]}
}
```

`seen` 节选省略了 aliases/id_keys/year/retracted_alerted/first_seen_window 字段；实际输出全部保留。R001 的键已在上一快照中且版本不更高，被抑制为 `duplicate_suppressed`，不产生提醒。`/app/output/result.json` 须按当前案例 `output_contract` 映射逐条处置、证据、提醒、快照与不确定性。
