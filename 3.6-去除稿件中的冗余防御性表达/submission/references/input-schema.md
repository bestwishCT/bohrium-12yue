# 对照台账 input.json 结构

```json
{
  "case_id": "C01",
  "records": "研究记录全文",
  "original": "完整原稿，段落以空行分隔",
  "authorized_paragraphs": [1, 2],
  "locked_segments": ["必须逐字保留的片段"],
  "protected": [
    {"id": "P1", "kind": "negative_result", "text": "对照组无显著变化（阴性结果）"},
    {"id": "P2", "kind": "qualifier", "text": "非随机设计"},
    {"id": "P3", "kind": "limitation", "text": "样本量为40"}
  ],
  "supported_limitations": [
    {"phrase": "非随机设计", "record_quote": "本研究为非随机设计"}
  ],
  "redundant_targets": [
    {"id": "D1", "text": "不能排除其他未知因素的影响，读者应对结果继续存疑。"}
  ]
}
```

## 规则

1. `original` 逐字来自案例原稿；段落按空行切分，索引从 0 开始。
2. `authorized_paragraphs`：编辑要求允许修改的段索引；未限定全文时置 null（全部可改），锁定片段仍受保护。
3. `protected`：必要限定、阴性结果、记录报告的限制、比较对象与方向、作者后续建议；每项 text 必须逐字存在于原稿（脚本拒绝伪造锚点）。宁可多登记。
4. `supported_limitations`：记录真实支持的限制；record_quote 逐字来自记录。这些退让不是清理对象。
5. `redundant_targets`：只有对照记录确认无据/空泛的表达才登记；登记后 check 要求删除并有改动记录覆盖。拿不准的不登记，保留原样并写入 uncertainties。
6. 台账不是答案；修订稿由 Agent 对照记录完成。

## result.json（DW02）结构

```json
{
  "case_id": "C01",
  "result": {"text": "完整修订稿"},
  "evidence": {"changes": [
    {"id": "CH1", "original_quote": "原文逐字片段", "revised_quote": "改后逐字片段或空",
     "record_basis": "记录逐字依据或 null", "reason": "为什么改/删"}
  ]},
  "status": "complete",
  "uncertainties": []
}
```
