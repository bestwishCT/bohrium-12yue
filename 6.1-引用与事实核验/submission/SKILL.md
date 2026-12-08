---
name: citation-fact-audit
description: Audit whether citations actually support the claims they are attached to, verify factual and numeric consistency, and deliver an evidence-bound finding list with verbatim locators, severity and revision advice. Use for 引用与事实核验、引用支持判定、事实来源可靠性、证据定位、数值与统计一致性、论证链与学术规范核查、citation support checking、fact verification、claim-evidence alignment, and tasks that provide /input/case.json plus /input/task.md and require /app/output/result.json.
---

# 引用与事实核验

## 目标

对给定稿件快照完成逐条、可复核的引用与事实审查：区分"引用存在"与"引用支持结论"，把每条判定落到原文位置，区分事实错误、证据不足、规范问题和建议性意见，无法核验的条目标记待复核而不是断言错误。不负责润色、综述写作和数据建模，不替代作者对结论的判断。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际关联材料（全文、摘录、参考文献列表、PDF 解析文本）。当前任务的检查项、证据范围和 `output_contract` 优先于本 Skill 的通用默认值。
2. 每处引用标记都要有一条判定；六类检查面（事实核验、引用支持、方法设计、统计报告、论证链、学术规范）都要有覆盖记录。不得只报显眼问题，不得静默漏项。
3. 只引用真实输入中的连续原文。`location.quote`、`evidence[].quote` 必须逐字出现在对应章节；`citation_support.source_quote` 必须逐字出现在被引来源提供的原文中。不得补造引文、来源内容、撤稿记录或基准分数。
4. 来源原文未提供时，支持程度只能是 `cannot_determine`，状态只能是 `needs_recheck`（待复核），并写明缺什么材料；禁止把"拿不到原文"写成"引用不支持"。
5. `/app/output/result.json` 必须含正确 `case_id` 和原 `output_contract` 的全部字段，保持其字段名、类型、枚举和嵌套结构。中间文件放 `/app/work`，最终结果放 `/app/output`。尽早保存诚实的部分结果，再增量完善。

## 执行流程

### 1. 读取输入并盘点

记录任务要求的检查项、材料形态（电子全文/扫描 PDF/仅摘要）、参考文献是否附原文。PDF 先用环境提供的解析工具得到文本，再把文本按章节写入 case 可定位的结构；解析失败按异常处理，不宣称读过全文。

```bash
python3 /skills/weekly-skill/scripts/citation_audit.py extract --case /input/case.json --out /app/work/audit
```

脚本仅依赖 Python 3.9+ 标准库，生成：

- `/app/work/audit/inventory.json`：章节、参考文献（含 `source_text_available`）、全部数字型引用标记实例（`[1]`、`[2,3]`、`[4-6]`）、数值不一致 lint 标记。
- `/app/work/audit/findings.template.json`：每处引用一条待填判定 + 六类覆盖骨架，不是可提交答案。

立即核对 `material_source_path`、章节数、引用实例数与原始输入一致。启发式定位错误时改用 `--material-path '$.input.manuscript'` 显式指定，或按原始输入重建同结构 inventory；不得修改原输入迁就脚本。逐条对齐后才把 `material_selection_verified` 改为 `true`，`audit` 会拒绝未确认盘点。

### 2. 先保存可恢复的部分结果

按当前案例 `output_contract` 创建 `/app/output/result.json` 骨架：正确 `case_id`、契约允许的部分完成状态、已有字段和"尚待逐条判定"的限制。之后每形成有效中间成果就更新。

### 3. 逐条判定引用支持

阅读 [audit-rubric.md](references/audit-rubric.md)。把模板复制为 `/app/work/audit/adjudications.json`，对每条引用判定：

- 找到被引来源在材料中的原文；按语义对齐给出 `fully_supported / partially_supported / not_supported / cannot_determine`，并摘录逐字 `source_quote`。
- 结论超出引文范围（全称量词、人群外推、方向相反、数值不符）判 `not_supported` 或 `partially_supported`，写明超出部分。
- 引用标记在参考文献列表中无对应条目：悬空引用，判 `issue`（规范问题或错误），不得 pass。
- 来源原文缺失：`cannot_determine + needs_recheck`，`missing_info` 写清需要哪篇原文的哪部分。
- 预印本与正式版本不一致、撤稿或更正信息：以材料中实际存在的版本记录为准；材料没有的信息不得虚构，标待复核。

每条 `issue/needs_recheck` 必填：`location`（section_id + locator + 逐字 quote）、`evidence`、`basis`（判定依据）、`suggestion`（可执行修改建议）、严重度与分级依据。

### 4. 六类覆盖与数值 lint

- 对六类检查面逐一写明 `checked`、`note` 或关联 `finding_ids`；确实无法检查的类写 `checked: false` 并说明原因，最终状态不得标 complete。
- 脚本 lint 会标出同名数量（如样本量）在不同章节取值不一致。每条 lint 必须给 `confirmed / dismissed / needs_recheck` 处置和理由；`confirmed` 必须关联一条 `issue` 判定。lint 只是线索，分组样本量与总样本量不同等情形应写明理由后 `dismissed`，不得机械报错。
- 补充引用之外的发现（事实错误、统计口径矛盾、论证跳跃、规范缺失）时追加新 finding，编号自定义，但字段要求相同。

### 5. 机械校验

```bash
python3 /skills/weekly-skill/scripts/citation_audit.py audit --inventory /app/work/audit/inventory.json --adjudications /app/work/audit/adjudications.json --out /app/work/audit/audit.json
```

脚本拒绝：未确认盘点、漏判引用、缺失覆盖类、伪造引文、来源缺失却断言错误、悬空引用 pass、`needs_recheck` 缺 `missing_info`、confirmed lint 无关联 issue。修复真实判断问题，不要绕过校验。

### 6. 映射到原输出契约

把 `audit.json` 映射到 `/app/output/result.json`，不是盲目改名。结果至少反映：正确输入标识；逐条问题（位置、原文、判定、严重度、修改建议）；依据与边界（错误/证据不足/建议分开）；结果状态（通过、问题、待复核、未检查项）；不确定性、材料缺失与真实运行记录。原契约占用同名字段时忠实采用原字段与允许值；全量审计可另存 `/app/output/audit.json`（确认契约允许）。

### 7. 独立复核

```bash
python3 /skills/weekly-skill/scripts/citation_audit.py check --inventory /app/work/audit/inventory.json --audit /app/work/audit/audit.json --result /app/output/result.json
```

再逐项检查 [runtime-and-output.md](references/runtime-and-output.md)。`check` 重验全部判定、逐字引文、六类覆盖、待复核清单和递归 JSON Schema；非标准契约给警告，必须人工补核，不能把有警告解释为全部语义已被机器证明。

## 异常处理

| 情况 | 处理 |
|---|---|
| 材料为空/仅摘要 | 按契约返回合法空/部分结果，覆盖记录写明无对象或范围受限，不制造内容 |
| PDF 无法解析/扫描件 | 记录真实错误与受影响章节，相关条目标待复核，不宣称读过全文 |
| 被引原文取不到/无权限 | `cannot_determine + needs_recheck`，写明缺失材料与获取入口 |
| 引用标记严重歧义（编号错位、作者-年份混用） | 记录歧义本身为规范问题，支持判定标待复核 |
| 来源撤稿/版本不一致 | 仅依据材料中实际记录判定；无记录则待复核，不虚构撤稿信息 |
| 中途预算不足 | 保留已校验部分结果、未完成清单和具体限制，不将部分结果标为完整 |

## 适用范围与资源

适用于附带参考文献与（部分）来源原文的稿件引用支持判定、事实与数值一致性核查、证据定位和严重度分级；不声称替代全文翻译、数据重分析或投稿决策。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/citation_audit.py`：盘点、证据绑定校验、覆盖门禁与结果检查。
- `references/audit-rubric.md`：判定分类、支持程度边界、严重度锚点、定位串格式。
- `references/runtime-and-output.md`：路径、状态、契约核验与提交前自查。
- `references/minimal-example.md`：明确标注为合成示意的最小输入、调用和输出，非正式答案。
