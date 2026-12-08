# 最小调用示例（合成示意，非正式案例答案）

以下为自编合成轮次，仅说明接口。

## turn.json（片段）

```json
{
  "case_id": "demo", "request_id": "T01",
  "request": "请把最初source.txt中的原稿完整忠实地译成英文，保留全部内容和判断。",
  "attachments": [{"name": "source.txt", "version": "v1",
                   "text": "本研究不是随机设计。干预组提高12分。"}],
  "history": []
}
```

## 调用

```bash
python3 scripts/scope_router.py route --turn turn.json --out decision.json
# Agent 确认 tasks：faithful_translate / source.txt@v1 / full
python3 scripts/scope_router.py check --turn turn.json --decision decision.json --delivery delivery.json
```

## delivery.json（示意）

```json
{
  "case_id": "demo", "request_id": "T01", "status": "delivered",
  "outputs": [{
    "task_index": 0, "action": "faithful_translate",
    "source_name": "source.txt", "source_version": "v1",
    "text": "This study is not a randomized design. The intervention group improved by 12 points.",
    "alignment": [
      {"source_sentence": "本研究不是随机设计。", "translated_sentence": "This study is not a randomized design."},
      {"source_sentence": "干预组提高12分。", "translated_sentence": "The intervention group improved by 12 points."}
    ]
  }]
}
```

## 示意输出

```json
{"errors": [], "status": "checked", "task_count": 1, "warnings": []}
```

若译文丢掉否定（"is a randomized design"）或漏掉第二句，check 会拒绝。
