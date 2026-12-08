# 最小调用示例（合成示意，非正式案例答案）

以下输入、输出均为本地合成示意，仅说明接口与流程；不是任何正式案例的结果。

## 合成输入

材料 `demo/papers/paper-a.txt`（`\f` 为分页符）：

```
钙钛矿太阳能电池的效率达到 24.5%。\f氯化甲胺添加剂改善钙钛矿薄膜的结晶质量。
```

批注侧车 `annotations.json`（示意，模拟 PDF 批注导出）：

```json
{"annotations": [
  {"annotation_id": "A1", "file": "papers/paper-a.txt", "page": 1, "type": "highlight",
   "color": "yellow", "quote": "钙钛矿太阳能电池的效率达到 24.5%", "comment": "关键指标"},
  {"annotation_id": "A2", "file": "papers/paper-a.txt", "page": 2, "type": "underline",
   "color": "green", "quote": "氯化甲胺添加剂改善钙钛矿薄膜的结晶质量", "comment": "方法要点"}
]}
```

`case.json`（示意）：`{"case_id": "demo-001", "output_contract": {"required": ["case_id", "status", "notes", "uncertainty"]}}`

## 调用

```bash
python3 scripts/notes.py extract --annotations annotations.json --root demo --out work --case case.json
# 核对锚点后将 extract_verified 置 true；编写 notes.json（两条笔记 + 一条实体关联）
python3 scripts/notes.py build --inventory work/inventory.json --notes notes.json --out work/store.json
python3 scripts/notes.py search --store work/store.json --query "效率" --topk 3
python3 scripts/notes.py check --inventory work/inventory.json --store work/store.json --result result.json
```

## 示意输出（节选）

`build` stdout：

```json
{"status": "ok", "summary": {"annotation_count": 2, "valid_count": 2, "note_count": 2, "link_count": 1, "parked_count": 0}}
```

`result.json`（示意，字段以实际案例契约为准）：

```json
{
  "case_id": "demo-001",
  "status": "complete",
  "notes": [
    {"note_id": "N1", "kind": "conclusion", "claim": "电池效率达到百分之二十四点五",
     "annotation_ids": ["A1"], "evidence": ["效率达到 24.5%"],
     "sources": [{"annotation_id": "A1", "file": "papers/paper-a.txt", "page": 1, "type": "highlight"}]}
  ],
  "uncertainty": []
}
```

`check` 输出 `{"status": "checked", "errors": [], "warnings": []}` 后方可交付。
