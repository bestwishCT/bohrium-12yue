---
name: logic-argument-review
description: Review the logic between claims and evidence in a paper - extract an assertion ledger separating author claims, cited opinions and hypotheses, check evidence support, reasoning jumps, causal overclaims and cross-section consistency, and deliver findings with verbatim sentence locators, explainable severity and executable revision advice. Guards against misattribution, generic suggestions and truncated full-text claims. Use for 论文逻辑与论证审查、论点抽取、证据支撑、推理链、章节衔接、前后一致性、结论超出数据、相关当因果、argument and logic peer review, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 论文逻辑与论证审查

## 目标

对给定论文识别主张与证据之间的断裂：结论强度超出数据、引用不支持观点、方法回答不了研究问题、引言承诺未交付、讨论用因果表述描述相关性设计。产出带逐字句子定位、类型、可解释严重度和可执行修改建议的问题清单。不把转述他人观点、明示假设情形、有意设置的对照误判为作者自相矛盾；不在长文截断后宣称完成全文审查。不负责润色、查重、参考文献格式检查、数据重分析与投稿策略。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际论文材料。当前任务的检查项、证据范围和 `output_contract` 优先于本 Skill 的通用默认值。
2. 主张清单逐条判定，四个逻辑检查面（论点抽取、证据支撑、推理链、章节衔接）与六类审查面都要有覆盖记录；每个章节都要有通读记录。不得静默漏项，不得只报显眼问题。
3. 只引用真实输入中的连续原文。`location.quote`、`evidence[].quote`、主张证据必须逐字出现在对应章节。跨章节矛盾必须同时引到两侧原文。不得补造主张、证据或基准分数。
4. 转述他人观点（cited_opinion）与明示假设（hypothesis）不是作者主张；把这类文本报成作者缺陷必须先写 `attribution_check` 说明为何仍成立（如作者 endorse 并用作自身论证前提）。无法核验的条目标待复核并写明缺什么，不断言错误。
5. `/app/output/result.json` 必须含正确 `case_id` 和原 `output_contract` 的全部字段，保持字段名、类型、枚举和嵌套结构。中间文件放 `/app/work`，最终结果放 `/app/output`。尽早保存诚实的部分结果，再增量完善。

## 执行流程

### 1. 读取输入并盘点

记录任务检查项、材料形态（电子全文/扫描 PDF/仅摘要）、章节完整性。PDF 先用环境提供的解析工具得到文本再按章节组织；解析失败或章节缺失按异常处理，不宣称读过全文。

```bash
python3 /skills/weekly-skill/scripts/logic_audit.py extract --case /input/case.json --out /app/work/logic
```

脚本仅依赖 Python 3.9+ 标准库，生成：

- `/app/work/logic/inventory.json`：章节、主张清单（含类型提示 author_claim / cited_opinion / hypothesis）、跨章节 lint（相关当因果、观察性设计+讨论因果句、引言承诺句、样本量矛盾）。
- `/app/work/logic/logic.template.json`：逐条主张判定占位 + 四检查面/六类覆盖 + 逐章节通读记录 + lint 处置占位，不是可提交答案。

立即核对 `material_source_path`、章节数、主张数与原始输入一致；定位错误时用 `--material-path '$.input.manuscript'` 显式指定或按原输入重建 inventory，不得修改原输入迁就脚本。对齐后才把 `material_selection_verified` 置 `true`，`audit` 拒绝未确认盘点。

### 2. 先保存可恢复的部分结果

按当前案例 `output_contract` 创建 `/app/output/result.json` 骨架：正确 `case_id`、契约允许的部分完成状态、已有字段和"尚待逐条审查"的限制。之后每形成有效中间成果就更新。

### 3. 逐条判定主张与问题

阅读 [logic-rubric.md](references/logic-rubric.md)。把模板复制为 `/app/work/logic/logic.json`：

- 主张清单：确认或更正类型提示；给 `supported / partially_supported / unsupported / cannot_determine`（转述/假设可用 `not_applicable`）；supported 以上必须附逐字证据；unsupported 的作者主张必须关联问题 finding；cannot_determine 必须写 `missing_info`。
- 问题 finding：`facet`、`category`、`logic_type`（claim_overstrength / evidence_missing / reasoning_jump / circular_argument / hasty_generalization / cross_section_inconsistency / promise_not_delivered / attribution_error / other）、`status`、`verdict`、`severity`、`severity_basis`（是否影响主结论/可修正/影响可复现性）、`location`（section_id + locator + 逐字 quote）、`evidence`、`basis`、`suggestion`。
- 建议必须可执行：改哪一句、补什么证据、把哪个结论强度降下来。"建议补充论证""建议加强逻辑"这类空话会被脚本拒绝。
- 跨章节矛盾（cross_section_inconsistency）必须附至少两个不同章节的逐字证据；引言承诺未交付的确认必须同时引到承诺句与交付章节原文。
- lint 逐条给 `confirmed / dismissed / needs_recheck` 和理由；已交付的承诺、转述他人因果结论、明示假设应写明理由后 `dismissed`。`confirmed` 必须关联 issue finding，且引文含触发文本（脚本按类型正则回验）。
- 每条 finding 登记进其 facet 与 category 覆盖表；每章节写通读记录，未通读必须写原因且最终状态不得 complete。

### 4. 机械校验

```bash
python3 /skills/weekly-skill/scripts/logic_audit.py audit --inventory /app/work/logic/inventory.json --review /app/work/logic/logic.json --out /app/work/logic/audit.json
```

脚本拒绝：未确认盘点、漏判主张、缺失覆盖、伪造引文、误归因（转述/假设被报成作者缺陷而无 attribution_check）、空话建议、跨章节矛盾单侧证据、严重度无依据、待复核缺缺失信息、confirmed lint 无关联判定。修复真实判断问题，不要绕过校验。

### 5. 映射到原输出契约

把 `audit.json` 映射到 `/app/output/result.json`：正确输入标识；主张清单与逐条问题（位置、类型、严重度、依据、建议）；四检查面与六类覆盖、逐章节通读记录；待复核与未检查项及原因；不确定性、材料缺失与真实运行记录。原契约占用同名字段时忠实采用原字段与允许值；全量审查单可另存 `/app/output/logic-audit.json`（确认契约允许）。

### 6. 独立复核

```bash
python3 /skills/weekly-skill/scripts/logic_audit.py check --inventory /app/work/logic/inventory.json --audit /app/work/logic/audit.json --result /app/output/result.json
```

再逐项检查 [runtime-and-output.md](references/runtime-and-output.md)。`check` 重验全部判定、主张覆盖、逐字引文、覆盖与通读一致性、待复核清单和递归 JSON Schema；非标准契约给警告，必须人工补核，不能把有警告解释为全部语义已被机器证明。

## 异常处理

| 情况 | 处理 |
|---|---|
| 材料为空/仅摘要 | 按契约返回合法空/部分结果，覆盖记录写明无对象或范围受限，不制造内容 |
| 解析失败/扫描版无文本 | 记录真实错误与受影响章节，通读记录标未读，相关条目标待复核 |
| 超长截断 | 未通读章节如实记录，最终状态不得 complete，跨章节结论只覆盖已读部分 |
| 引用无法获取 | 转述忠实性标 cannot_determine + missing_info，不断言引用不支持 |
| 章节缺失 | 覆盖表写 checked false + 原因；承诺-交付检查注明范围受限 |
| 中途预算不足 | 保留已校验部分结果、未完成清单和具体限制，不将部分结果标为完整 |

## 适用范围与资源

适用于附带完整或部分章节的论文主张-证据对齐、推理链与跨章节一致性审查；不声称替代查重、格式检查、统计复算或投稿决策。主张抽取与 lint 是确定性线索，最终判定由 Agent 基于原文语义作出并被脚本回验证据。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/logic_audit.py`：主张盘点、证据绑定校验、误归因防护、覆盖门禁与结果检查。
- `references/logic-rubric.md`：主张类型与支持度边界、逻辑缺陷类型、严重度判据、lint 处置规则。
- `references/runtime-and-output.md`：路径、输出语义与提交前自查。
- `references/minimal-example.md`：明确标注为合成示意的最小输入、调用和输出，非正式答案。
