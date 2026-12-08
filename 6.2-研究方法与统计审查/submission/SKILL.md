---
name: methods-stats-review
description: Review research design, variable definitions, statistical methods, sample size and results reporting with an evidence-bound review sheet - verbatim locators, defect nature, severity and executable revision advice. Detects correlation-as-causation, p-value misreads, significance mismatches, uncorrected multiple comparisons and cross-section numeric conflicts, and separates "not reported" from "done wrong". Use for 研究方法与统计审查、研究设计审查、变量定义、统计方法核对、样本量与检验效能、结果报告审查、p值误读、相关当因果、methods and statistics peer review, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 研究方法与统计审查

## 目标

对给定稿件走完"研究设计—变量定义—统计方法—样本量—结果报告"五个检查面，产出一份作者可逐条回复的审查单：问题在哪一段哪一句、属于哪类缺陷、严重到什么程度、依据是什么、应该怎么改。把"作者没有报告"和"作者做错了"分开；不把可接受做法判成硬伤，也不把硬伤写成建议。不负责文献检索、翻译、润色、代写审稿结论或投稿决策。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际稿件材料。当前任务的检查项、证据范围和 `output_contract` 优先于本 Skill 的通用默认值。
2. 五个方法学检查面与六类审查面（事实核验、引用支持、方法设计、统计报告、论证链、学术规范）都要有覆盖记录；每条统计红旗 lint 都要有处置。不得静默漏项。
3. 只引用真实输入中的连续原文。`location.quote` 与 `evidence[].quote` 必须逐字出现在对应章节。统计判定必须引用实际统计文本：p 值问题要引到含 p 值的那句话，相关当因果要引到相关/因果表述句。不得补造统计输出、样本量计算或基准分数。
4. `defect_nature = not_reported`（未报告）只能判 `insufficient_evidence` 或 `convention_issue`，禁止判 `error`；无法确认的条目标 `needs_recheck` 并写明缺什么，不凭空补结论。
5. `/app/output/result.json` 必须含正确 `case_id` 和原 `output_contract` 的全部字段，保持字段名、类型、枚举和嵌套结构。中间文件放 `/app/work`，最终结果放 `/app/output`。尽早保存诚实的部分结果，再增量完善。

## 执行流程

### 1. 读取输入并盘点

记录任务检查项、材料形态（电子全文/扫描 PDF/仅摘要）、统计输出是否可得。PDF 先用环境提供的解析工具得到文本再按章节组织；解析失败按异常处理，不宣称读过全文。

```bash
python3 /skills/weekly-skill/scripts/methods_stats_audit.py extract --case /input/case.json --out /app/work/review
```

脚本仅依赖 Python 3.9+ 标准库，生成：

- `/app/work/review/inventory.json`：章节与八类确定性红旗 lint：相关当因果、观察性设计+讨论因果句、p 值与显著性表述矛盾、以不显著证明无效、p 值概率化误读、多重比较未说明校正、样本量无估算依据、跨章节样本量矛盾。
- `/app/work/review/review.template.json`：五检查面 + 六类覆盖骨架与全部 lint 处置占位，不是可提交答案。

立即核对 `material_source_path`、章节数与原始输入一致；定位错误时用 `--material-path '$.input.manuscript'` 显式指定或按原输入重建 inventory，不得修改原输入迁就脚本。对齐后才把 `material_selection_verified` 置 `true`，`audit` 拒绝未确认盘点。

### 2. 先保存可恢复的部分结果

按当前案例 `output_contract` 创建 `/app/output/result.json` 骨架：正确 `case_id`、契约允许的部分完成状态、已有字段和"尚待逐条审查"的限制。之后每形成有效中间成果就更新。

### 3. 逐面审查并填写审查单

阅读 [review-rubric.md](references/review-rubric.md)。把模板复制为 `/app/work/review/review.json`：

- 按五个检查面逐面读原文：设计与研究问题是否匹配、变量定义/测量/编码是否一致、检验方法与数据结构和独立性是否匹配、样本量估算与失访处理、效应量/置信区间/精确 p 值/图表与正文一致性。
- 每个问题一条 finding：`facet`、`category`、`defect_nature`（misuse/not_reported/inconsistent/design_gap）、`status`、`verdict`、`severity`、`location`（section_id + locator + 逐字 quote）、`evidence`、`basis`、`suggestion`。critical 必须写 `severity_basis`。
- lint 只是线索不是结论：逐条给 `confirmed / dismissed / needs_recheck` 和理由。分组 n 与总 N 不同、转述他人因果结论、已声明的假设情形等应写明理由后 `dismissed`；`confirmed` 必须关联判定 finding，且该 finding 的引文必须含对应统计文本（脚本按类型正则回验）。
- 每条 finding 必须登记进其 facet 与 category 的覆盖表 `finding_ids`。

### 4. 机械校验

```bash
python3 /skills/weekly-skill/scripts/methods_stats_audit.py audit --inventory /app/work/review/inventory.json --review /app/work/review/review.json --out /app/work/review/audit.json
```

脚本拒绝：未确认盘点、缺失检查面/类覆盖、finding 未登记覆盖表、伪造引文、统计判定未引实际统计文本、未报告判成错误、待复核缺缺失信息、confirmed lint 无关联判定、dismissed 无理由。修复真实判断问题，不要绕过校验。

### 5. 映射到原输出契约

把 `audit.json` 映射到 `/app/output/result.json`：正确输入标识；逐条问题（位置、缺陷类型、严重度、依据、修改建议）；五检查面与六类覆盖；待复核与未检查项及原因；不确定性、材料缺失与真实运行记录。原契约占用同名字段时忠实采用原字段与允许值；全量审查单可另存 `/app/output/review-audit.json`（确认契约允许）。

### 6. 独立复核

```bash
python3 /skills/weekly-skill/scripts/methods_stats_audit.py check --inventory /app/work/review/inventory.json --audit /app/work/review/audit.json --result /app/output/result.json
```

再逐项检查 [runtime-and-output.md](references/runtime-and-output.md)。`check` 重验全部判定、逐字引文、覆盖一致性、待复核清单和递归 JSON Schema；非标准契约给警告，必须人工补核，不能把有警告解释为全部语义已被机器证明。

## 异常处理

| 情况 | 处理 |
|---|---|
| 材料为空/仅摘要 | 按契约返回合法空/部分结果，覆盖记录写明无对象或范围受限，不制造内容 |
| 缺页/扫描件识别失败/图表无法解析 | 记录真实错误与受影响章节，相关条目标待复核，不宣称读过 |
| 统计输出缺失 | 只依据正文可见数值判断；无法复算的标待复核，不虚构统计量 |
| 语言混杂 | 按实际文本检测（中英正则均覆盖），术语歧义写入依据 |
| 材料不足以判断 | `needs_recheck + missing_info`，不凭空补结论 |
| 中途预算不足 | 保留已校验部分结果、未完成清单和具体限制，不将部分结果标为完整 |

## 适用范围与资源

适用于附带方法/结果章节的稿件方法学与统计报告审查；不声称替代原始数据重分析、统计复算或投稿决策。lint 是确定性线索，最终判定由 Agent 基于原文语义作出并被脚本回验证据。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/methods_stats_audit.py`：盘点、红旗检测、证据绑定校验、覆盖门禁与结果检查。
- `references/review-rubric.md`：五检查面清单、缺陷性质与严重度锚点、lint 处置规则。
- `references/runtime-and-output.md`：路径、输出语义与提交前自查。
- `references/minimal-example.md`：明确标注为合成示意的最小输入、调用和输出，非正式答案。
