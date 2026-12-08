# 最小调用示例（合成示意，非正式案例答案）

以下为自编合成段落，仅说明接口与保真检查，不代表任何固定案例内容。

## targets.json（片段）

```json
{
  "case_id": "demo",
  "passages": [
    {"id": "E01", "original": "初步测试显示识别准确率为92%[3]。",
     "protected": {"qualifiers": [], "citations": ["[3]"], "facts": ["识别准确率"]}}
  ],
  "document": [
    {"index": 0, "text": "引言段，不在编辑范围。", "passage_id": null},
    {"index": 1, "text": "初步测试显示识别准确率为92%[3]。", "passage_id": "E01"}
  ]
}
```

## 调用

```bash
python3 scripts/rewrite_guard.py template --input targets.json --out rewrites.template.json
# 填写 rewrites.json：replacement 改为更直接的陈述，保留 92% 与 [3]
python3 scripts/rewrite_guard.py check --input targets.json --rewrites rewrites.json
python3 scripts/rewrite_guard.py assemble --input targets.json --rewrites rewrites.json --out full.txt
```

## 示意输出

```json
{"errors": [], "kept_asis": [], "passage_count": 1, "status": "checked", "warnings": []}
```

若替换稿删掉 `[3]` 或把 92% 改成 95%，check 会分别报"citation lost"与"numbers dropped/not grounded"并拒绝。
