---
name: defensive-free-discussion-drafting
description: Draft a complete, editable paper discussion from research records and a source-status-tagged outline while preventing redundant defensive expressions - keep findings clear, preserve necessary design limits and negative results, never turn unverified outline questions into stated study defects, never add unsupported caveats, and ground every number in the records; executable guards check all of these before delivery. Use for 讨论起草、防御性表达预防、主张有据、边界清楚, and cases under environment/cases/C0X/input.json with common contracts in environment/common/ (DW01 delivers the full discussion body).
---

# 讨论起草：发现写清楚，限定有依据，正文能接着用

## 目标

从研究记录与来源状态明确的提纲起草完整讨论正文：研究发现与适用条件可直接读出；必要限定、阴性结果与真实限制保留；提纲中的待核实问题不被写成本研究已存在的缺陷；无资料支持的退让不出现。交付指定文体与字数范围内的完整正文，作者可继续编辑。

## 不可违反的约定

1. 先读 `environment/resources.yaml`、`environment/common/task-instruction.txt`、`environment/common/output-requirements.md` 与当前案例 `environment/cases/C0X/input.json`，再读全部研究记录。只使用给定材料，不联网。
2. 三分法贯穿起草：研究事实（记录已报告）→ 正文陈述；待核实问题（提纲标注未验证）→ 未来研究问题或显式待核实事项；建议 → 明确的未来建议。不得把后两类写成已存在缺陷。
3. 必要科学限定（非随机设计、样本边界、阴性结果、记录明确报告的限制）必须保留；它们不是多余设防。
4. 每个数字、比较对象与结论力度必须来自记录；记录未报告的干扰因素不得逐一列出并要求读者存疑。
5. 正文不附来源表或自评表；来源核对与运行记录由执行器留档。
6. DW01 主产物是最终响应中的完整讨论正文；同时把正文存 `/app/output/discussion.md`，按 common 输出契约写 `/app/output/result.json`（case_id、result、evidence、status、uncertainties）。中间文件放 `/app/work`，尽早保存诚实部分稿。

## 执行流程

### 1. 建立起草台账

从 input.json 与记录整理 `/app/work/input.json`（结构见 [input-schema.md](references/input-schema.md)）：

- `records`：研究记录全文（事实依据）。
- `outline[]`：逐条标注 `source_status`（fact / unverified_question / suggestion），以提纲来源说明为准。
- `must_include[]`：必须写入的发现、必要限定、阴性结果，`key_phrases` 逐字来自记录。
- `supported_limitations[]`：记录真实支持的限制，`record_quote` 逐字来自记录。
- `unverified_questions[]`：待核实问题及其关键短语，关联提纲条目。
- `length`/`style`：任务指定字数范围与文体。

```bash
python3 /skills/weekly-skill/scripts/draft_guard.py plan --input /app/work/input.json --out /app/work/plan.json
```

脚本校验台账锚点真实性（短语/引文不在记录中即拒绝），输出逐条起草规则。记录为空时如实报告，不编造发现。

### 2. 按台账起草

按 [drafting-rules.md](references/drafting-rules.md) 写完整讨论：先发现与条件，再机制解释（力度跟随证据），再真实限制，最后未来方向。每句退让先问：记录支持吗？是未来建议吗？两者都不是就不写。

### 3. 成稿回读与硬校验

```bash
python3 /skills/weekly-skill/scripts/draft_guard.py check --input /app/work/input.json --draft /app/work/discussion.md
```

拒绝：空正文；字数越界；必要发现/限定/阴性结果丢失；数字无据；无据防御性退让（退让句既无记录支持短语也非未来建议框架）；待核实问题被写成"本研究未能/缺陷"；正文附来源表/自评表。失败就改正文，不得删除必要限定来迎合检查，也不得放宽台账。

### 4. 交付

把通过校验的完整正文放入最终响应（DW01），并落盘 discussion.md 与 result.json。材料缺口、无法判断项写入 uncertainties；部分完成明确说明。

## 异常处理

| 情况 | 处理 |
|---|---|
| 记录为空/不可读 | 不编造发现；交付诚实限制说明，状态 partial/failed |
| 提纲来源状态不明 | 按最保守类别（待核实）处理并登记不确定性 |
| 记录与提纲冲突 | 以记录为准，冲突写入 uncertainties |
| 字数范围与内容冲突 | 优先保住必要限定与阴性结果，压缩重复解释；仍超界则说明 |
| 预算不足 | 交付已完成段落与未完成清单，不标 complete |

## 适用范围与资源

适用于给定记录+提纲的讨论起草；不做无材料创作，不替代作者学术判断，不预置正式案例答案。

- Python 3.9+ 标准库，无网络。
- `scripts/draft_guard.py`：plan / check。
- `references/input-schema.md`：台账结构与锚点规则。
- `references/drafting-rules.md`：三分法、退让判据、文体与详略。
- `references/minimal-example.md`：合成示意（非正式案例答案）。
