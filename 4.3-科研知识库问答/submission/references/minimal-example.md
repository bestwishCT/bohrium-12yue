# 最小调用示例（合成示意，非正式案例答案）

以下输入、输出均为本地合成示意，仅说明接口与流程；不是任何正式案例的结果。

## 合成输入

知识库 `demo-lib/notes/device-a.md`：

```
器件 A 的光电转换效率为 24.5%，在 65 摄氏度下老化 500 小时后保持 90% 初始效率。

添加剂工程使用 氯化甲胺 改善结晶质量。
```

`case.json`（示意）：

```json
{"case_id": "demo-001",
 "questions": [{"question_id": "Q1", "question": "器件 A 的效率是多少？"},
               {"question_id": "Q2", "question": "器件 B 的开路电压是多少？"}],
 "output_contract": {"required": ["case_id", "status", "answers", "uncertainty"]}}
```

## 调用

```bash
python3 scripts/kbqa.py index --root demo-lib --out work --case case.json
# 核对索引后将 index_verified 置 true
python3 scripts/kbqa.py retrieve --index work/index.json --query "光电转换效率" --topk 3
# 阅读命中 chunk 后撰写 answers.json
python3 scripts/kbqa.py verify --index work/index.json --answers answers.json
python3 scripts/kbqa.py check --index work/index.json --answers answers.json --result result.json
```

## 示意输出（节选）

`retrieve` 首个命中：

```json
{"chunk_id": "notes/device-a.md#p001", "file": "notes/device-a.md", "paragraph_index": 1,
 "line_start": 1, "line_end": 1, "score": 5, "text": "器件 A 的光电转换效率为 24.5%，……"}
```

`result.json`（示意，字段以实际案例契约为准）：

```json
{
  "case_id": "demo-001",
  "status": "complete",
  "answers": [
    {"question_id": "Q1", "status": "answered", "answer": "24.5%。",
     "claims": [{"claim": "效率 24.5%", "citations": [{"file": "notes/device-a.md",
       "chunk_id": "notes/device-a.md#p001", "quote": "光电转换效率为 24.5%"}]}]},
    {"question_id": "Q2", "status": "insufficient_evidence",
     "answer": "库内没有器件 B 的记录。", "claims": [], "missing": ["缺器件 B 的文档"]}
  ],
  "uncertainty": []
}
```

`check` 输出 `{"status": "checked", "errors": [], "warnings": []}` 后方可交付。
