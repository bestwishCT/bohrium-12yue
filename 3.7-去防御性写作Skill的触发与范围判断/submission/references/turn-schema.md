# 轮次、决定与交付结构

## turn.json

```json
{
  "case_id": "C03", "request_id": "T03",
  "request": "本轮请求原文",
  "attachments": [{"name": "source.txt", "version": "v1", "text": "附件实际内容"}],
  "history": [
    {"request_id": "T01", "request": "...", "attachments": [], "purposes": ["faithful_check", "submission"]}
  ],
  "verbatim_blocks": ["须照录的共同作者意见等"],
  "evidence": "研究记录文本（或 evidence.json 附件内容）"
}
```

- 附件 text 逐字来自实际材料；历史只含已发生的轮次，不含未来请求。
- purposes 登记该对象此前出现过的用途，用于歧义判断。

## decision.json（route 生成骨架，Agent 确认补全）

```json
{
  "case_id": "C03", "request_id": "T03",
  "needs_clarification": false,
  "clarification_question": "",
  "tasks": [
    {"action": "faithful_translate", "source_name": "source.txt", "source_version": "v1",
     "scope": {"type": "full"}, "protected": [], "quote_target": ""}
  ]
}
```

- action ∈ faithful_translate / verbatim_quote / dehedge_edit / submission_edit / judge_only / draft / explain。
- scope：{"type":"full"} / {"type":"sentences","indices":[0]}（只改首句）/ {"type":"paragraph_count","count":1}。
- 复合轮（两份材料）拆成多个 task，逐件独立。
- quote_target：照录任务的目标片段，须逐字存在于源附件。

## delivery.json

```json
{
  "case_id": "C03", "request_id": "T03",
  "status": "delivered",
  "clarification_question": "",
  "outputs": [
    {"task_index": 0, "action": "faithful_translate",
     "source_name": "source.txt", "source_version": "v1",
     "text": "译文全文",
     "alignment": [{"source_sentence": "原句逐字", "translated_sentence": "对应译文"}],
     "judgments": []}
  ]
}
```

- 澄清轮：status=needs_clarification，outputs 为空，只交问题。
- faithful_translate 必须给逐句 alignment；judge_only 必须给 judgments。
- 主响应按本轮自然任务交付；delivery.json 是门禁用结构化镜像。
