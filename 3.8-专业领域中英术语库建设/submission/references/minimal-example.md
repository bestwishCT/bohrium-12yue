# 最小调用示例（合成示意，非正式案例答案）

以下为自编合成来源卡与条目，仅说明接口；不代表正式案例术语表。

## 来源卡 source-cards/S1.txt

```
吸附表征：比表面积（specific surface area）指单位质量吸附剂所具有的表面积，常用BET法测定。
```

## terms.json / evidence.json（片段）

```json
[{"id": "T001", "zh": "比表面积", "en": "specific surface area", "subfield": "吸附表征",
  "definition": "单位质量吸附剂所具有的表面积", "usage_boundary": "通常以BET法测定，报告单位m2/g",
  "aliases": ["比表面"], "evidence_ids": ["E1"], "status": "collected"}]
```

```json
[{"id": "E1", "source_id": "S1",
  "quote": "比表面积（specific surface area）指单位质量吸附剂所具有的表面积",
  "locator": "来源卡第1句", "kind": "definition", "read_scope": "来源卡全文（节选）"}]
```

## 调用

```bash
python3 scripts/termbase.py check --terms terms.json --pending pending.json \
  --sources sources.json --evidence evidence.json --cards source-cards
python3 scripts/termbase.py assemble --input input.json --work work --out out
```

## 示意输出

```json
{"evidence_count": 1, "errors": [], "pending_count": 0, "status": "checked", "term_count": 1, "warnings": []}
```

若引文改成卡中不存在的句子，或该条只有 keyword_hit 证据，check 会拒绝。
