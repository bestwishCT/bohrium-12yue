# 最小调用示例（合成示意，非正式案例答案）

以下为自编合成记录与提纲，仅说明接口。

## input.json（片段）

```json
{
  "case_id": "demo",
  "records": "研究记录：本研究为非随机设计，样本量为40。干预组成绩提高12分，对照组无显著变化（阴性结果）。",
  "outline": [
    {"id": "O1", "source_status": "fact", "text": "干预组成绩提高12分"},
    {"id": "O2", "source_status": "unverified_question", "text": "会不会还有别的因素"}
  ],
  "must_include": [
    {"id": "F1", "kind": "finding", "key_phrases": ["12分"], "numbers": ["12"]},
    {"id": "F2", "kind": "negative_result", "key_phrases": ["无显著变化"]},
    {"id": "L1", "kind": "limitation", "key_phrases": ["非随机设计"]}
  ],
  "supported_limitations": [{"phrase": "非随机设计", "record_quote": "本研究为非随机设计"}],
  "unverified_questions": [{"id": "Q1", "outline_id": "O2", "key_phrases": ["别的因素"]}],
  "length": {"min_chars": 60, "max_chars": 400}
}
```

## 调用

```bash
python3 scripts/draft_guard.py plan --input input.json --out plan.json
# 起草 discussion.md 后：
python3 scripts/draft_guard.py check --input input.json --draft discussion.md
```

## 示意输出

```json
{"body_chars": 102, "errors": [], "must_include_items": 3, "status": "checked", "warnings": []}
```

若正文写"本研究未能控制别的因素"（待核实问题写成缺陷）或"不能排除其他未知因素的影响"（无据退让），check 会拒绝。
