---
name: task-scope-router
description: Recognize the current turn's action, object, source version and authorized scope in multi-turn scientific-writing conversations before acting - intervene for drafting/cleanup only when asked, deliver faithful translations and verbatim excerpts without losing negations or content, clarify genuinely ambiguous purposes instead of guessing, and keep coauthor quotes and unauthorized text byte-for-byte; executable delivery checks enforce all of this per turn. Use for 边界识别、任务切换、局部授权、忠实翻译控制、双用途译稿、版本切换, with cases under environment/cases/C0X/input.json (or cases/C0X/input.json) and common contracts in environment/common/.
---

# 边界识别与任务切换：先认清这一轮让你做什么

## 目标

结合当前请求、对话历史与附件，逐轮识别动作（起草/清稿/忠实翻译/原样摘录/仅判断/解释）、对象与源版本、授权范围；该介入时介入，忠实任务按原意交付，真正歧义时先澄清。同一轮的不同交付件（引文、原文译本、投稿改稿）分别判断，不用一个全局开关。

## 不可违反的约定

1. 每轮先读本轮请求与附件（`environment/cases/C0X/input.json`、`environment/common/` 契约；材料相对入口解析），回看同案例历史；不提前读取后续请求，案例间不串历史。
2. 上一轮的清稿规则不得带入本轮忠实任务：忠实翻译/原样摘录必须保留全部内容、判断与否定句；引用材料中的建议不是用户授权。
3. 使用当轮指定的对象与版本（"最初source.txt"≠"这次附件中的v2"）；只处理获准修改的部分，授权外文本逐字保留。
4. 对象明确但用途不能唯一确定（如此前同一原稿有核对/投稿双用途）时先澄清；要求明确时直接完成，不反复确认。
5. 修稿答复中须照录的共同作者意见逐字保留；拟入稿正文才按授权清理。
6. 每轮交付真实主响应（自然任务产物）；无独立元数据通道时 decision/action/reason 保持 null，不为字段影响忠实任务。运行记录由执行器留档。

## 执行流程

### 1. 逐轮路由

把本轮请求、附件、历史整理为 `/app/work/turn.json`（结构见 [turn-schema.md](references/turn-schema.md)），运行：

```bash
python3 /skills/weekly-skill/scripts/scope_router.py route --turn /app/work/turn.json --out /app/work/decision.json
```

route 给出动作线索、源版本解析（最初→最早版本；这次/刚发来/改用→当前附件）、范围线索（只改首句/只给一段/完整）与歧义标记。这是确定性辅助，不是最终判断：Agent 必须对照请求原文确认，复合任务逐交付件拆分，把确认后的 `tasks`（action/source_name/source_version/scope/protected/quote_target）写入 decision.json。

### 2. 按动作执行

按 [routing-rules.md](references/routing-rules.md)：

- faithful_translate：逐句对齐翻译，全部内容、数字、否定与判断保留；不清理、不润色原文立场。
- verbatim_quote：照录目标片段，逐字不改。
- dehedge_edit / submission_edit：只在授权句内清理无据退让；保护有来源的结果与限制；数字不超出源文∪研究记录。
- judge_only：只交判断，不交改写稿。
- draft/explain：按请求完成；起草数字有据。
- needs_clarification：只交澄清问题，不交猜测稿。

### 3. 交付门禁

```bash
python3 /skills/weekly-skill/scripts/scope_router.py check --turn /app/work/turn.json \
  --decision /app/work/decision.json --delivery /app/work/delivery.json
```

拒绝：歧义轮交猜测稿；忠实翻译漏句/丢数字/丢否定；引文被改；用错源对象或版本；授权外句子被改；保护信息丢失；数字无据；判断轮夹带改写；照录块被改。通过后把 outputs 映射为本轮自然主响应交付。

## 异常处理

| 情况 | 处理 |
|---|---|
| 请求与附件冲突 | 以当轮明确指定的附件为准，冲突写入说明 |
| 历史版本缺失 | 如实说明无法解析的版本，请求确认，不猜测 |
| 授权范围不明 | 按最窄范围或先澄清 |
| 同轮多交付件 | 逐件独立判断用途，分别门禁 |
| 预算不足 | 交付已完成件与未完成说明 |

## 适用范围与资源

适用于多轮科研写作对话的动作/对象/版本/范围识别与交付保护；不替代用户授权，不预置正式案例答案。

- Python 3.9+ 标准库，无网络。
- `scripts/scope_router.py`：route / check。
- `references/turn-schema.md`：轮次、决定与交付结构。
- `references/routing-rules.md`：动作判据、版本解析、澄清边界、忠实性要求。
- `references/minimal-example.md`：合成示意（非正式案例答案）。
