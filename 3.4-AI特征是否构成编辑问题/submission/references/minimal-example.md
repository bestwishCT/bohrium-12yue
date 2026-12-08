# 最小调用示例（合成示意，非正式案例答案）

以下为自编合成候选，仅说明接口；不代表任何固定案例判定。

## candidates.json（片段）

```json
{
  "case_id": "demo",
  "candidates": [
    {"id": "demo-1", "text": "样本定义为年龄18岁及以上的成年人。",
     "location": "第2段第1句", "context": ["该定义用于后续亚组分析。"]}
  ]
}
```

## 调用

```bash
python3 scripts/verdict_guard.py template --input candidates.json --out verdicts.template.json
# 填写 verdicts.json：verdict=keep，context_function=正式定义，evidence 引用原句
python3 scripts/verdict_guard.py check --input candidates.json --verdicts verdicts.json
```

## 示意输出

```json
{"candidate_count": 1, "errors": [], "status": "checked",
 "verdict_counts": {"keep": 1, "revise": 0}, "warnings": []}
```

若把该定义判为 revise 且处理方向写"删除该定义句"，或 evidence 引用了原文不存在的句子，check 会拒绝。
