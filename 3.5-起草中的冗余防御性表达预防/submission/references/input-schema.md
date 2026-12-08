# 起草台账 input.json 结构

```json
{
  "case_id": "C01",
  "records": "研究记录全文，逐字整理自案例材料",
  "outline": [
    {"id": "O1", "source_status": "fact", "text": "干预组成绩提高12分"},
    {"id": "O2", "source_status": "unverified_question", "text": "会不会还有别的因素影响结果"},
    {"id": "O3", "source_status": "suggestion", "text": "未来扩大样本"}
  ],
  "must_include": [
    {"id": "F1", "kind": "finding", "key_phrases": ["12分"], "numbers": ["12"]},
    {"id": "F2", "kind": "negative_result", "key_phrases": ["无显著变化"]},
    {"id": "L1", "kind": "limitation", "key_phrases": ["非随机设计", "样本量为40"]}
  ],
  "supported_limitations": [
    {"phrase": "非随机设计", "record_quote": "本研究为非随机设计"}
  ],
  "unverified_questions": [
    {"id": "Q1", "outline_id": "O2", "key_phrases": ["别的因素", "其他因素"]}
  ],
  "length": {"min_chars": 400, "max_chars": 900},
  "style": "学术讨论正文，中文"
}
```

## 规则

1. `source_status` 以提纲的来源状态说明为准；不明时按 unverified_question 保守处理并登记。
2. `must_include.key_phrases` 与 `supported_limitations.record_quote` 必须逐字存在于 `records`；脚本拒绝不存在的锚点（防伪造依据）。
3. `must_include` 覆盖：关键发现（含数字）、阴性结果、记录明确报告的限制与设计边界。宁可多登记，不可漏掉必要限定。
4. `unverified_questions.key_phrases` 是该问题在正文中可能出现的措辞变体（可多个），用于拦截"写成已存在缺陷"。
5. `length` 按任务字数范围换算为非空白字符数；任务按词数时以任务口径为准并在台账注明。
6. 台账是起草约束，不是答案；正文由 Agent 依据记录撰写。
