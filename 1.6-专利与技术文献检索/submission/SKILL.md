---
name: patent-tech-search
description: Authorization-aware patent and technical literature search - patent number normalization with kind-code roles, priority-based family grouping with declared simple/extended scope, legal-status verification with query dates and staleness, green/yellow/red source tiers with degradation, and verbatim claim/topic evidence. Use for 专利与技术文献检索、patent family lookup、legal status checks、IPC/CPC topic search、number normalization、authorized-source audits, and tasks that provide /input/case.json plus /input/task.md and require /app/output/result.json.
---

# 专利与技术文献检索

## 目标

在授权范围内走通一次可核对的专利与技术文献检索：号码规范化并区分公开/申请/授权/优先权角色；同族归并必须给出依据与口径（simple/extended）；法律状态必须有来源证据、查询日期与滞后天数；绿/黄/红来源分级执行展示与降级规则；主题检索命中逐条锚定逐字证据。不做专利撰写、侵权判定、FTO 结论或价值评估；不绕过付费墙、不展示受限库原文。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`。当前任务的检索对象、授权来源清单、`as_of` 快照日期和 `output_contract` 优先于通用默认值。
2. 每条专利记录必须有族归属或显式 standalone 处置，且必须有法律状态条目；不得静默丢弃。
3. 只引用真实输入中逐字存在的文本。法律状态非 unknown 必须有所引记录 legal_status 字段中的逐字证据；记录没有状态文本时不得给出非 unknown 状态。
4. 红源（受限）文本一律不得引用，只能 existence-only 列出；黄源引用必须带来源署名；official_record 强度只能来自绿源。
5. `/app/output/result.json` 必须含正确 `case_id` 和原 `output_contract` 全部字段。
6. 中间文件放 `/app/work`，最终结果放 `/app/output`；尽早保存诚实的部分结果。

## 执行流程

### 1. 盘点来源、号码与记录

```bash
python3 /skills/weekly-skill/scripts/patents.py extract --case /input/case.json --out /app/work/patents
```

脚本仅依赖 Python 3.9+ 标准库，生成：

- `/app/work/patents/inventory.json`：来源（名称、绿/黄/红分级、许可说明、查询日期、版本）；每件专利的号码规范化结果（国家、数字、kind code、角色、规范化串、格式问题）、优先权号规范化、IPC/CPC 规范化、权利要求、源路径；技术文献条目；给定检索式。
- `/app/work/patents/analysis.template.json`：分析骨架（不是答案）。

号码规则见 [patent-rules.md](references/patent-rules.md)：公开/授权号按 kind code 定角色（A=公开、B=授权、U=实用新型），申请/优先权号保留系列/ serial 结构；各国数字长度有验证表，异常只标记不吞掉。核对来源、记录数、号码与原始输入一致；定位错误用 `--patents-path` / `--sources-path` 重跑。对齐后才把 `inventory_verified` 置 `true`；`analyze` 拒绝未确认盘点。

### 2. 先保存可恢复的部分结果

按 `output_contract` 创建 `/app/output/result.json` 骨架：正确 `case_id`、部分完成状态、已盘点号码与"族/状态分析尚未完成"的限制。

### 3. 填写族、状态、主题与授权分析

把模板复制为 `/app/work/patents/analysis.json`：

- `families`：`{family_id, members(≥2), scope: simple|extended, basis, notes}`。`shared_priority` 由脚本机械验证全体成员共享至少一个规范化优先权号；`declared_equivalent`/`manual` 必须写 notes 并附成员记录中的逐字证据。extended 口径必须写明扩展判据。
- `standalone`：未入族专利逐条给理由。
- `legal_status`：每件专利一条。`status ∈ granted/pending/withdrawn/rejected/expired/unknown`；`strength ∈ official_record/secondary_aggregator/unverified`；`query_date` 必填且不得晚于 `as_of`。非 unknown 必须附所引记录 legal_status 文本中的逐字 quote；unknown 必须写 note。红源专利只能 unknown（或另经授权公开记录核验）；unverified 强度只能 unknown；二手聚合来源会自动进入风险旗标。
- `claim_annotations`：`{record_id, claim_id, summary, quote}`，claim 指针必须真实，quote 在该权利要求文本中逐字出现；summary 不得超出引文范围。
- `topic_findings`：`{query_id?, expression, matched:[{record_id, quote}]}`；命中指针必须真实；红源记录只能 `{record_id, display:"restricted_existence_only"}` 不带 quote；黄源 quote 必须带 attribution。
- `authorization`：覆盖全部输入来源，tier 必须与声明一致，写 permitted_use；红源必须写降级方案。
- `manual_flags`：可选人工风险旗标（target/flag/recommendation）。

### 4. 机械校验与风险分级

```bash
python3 /skills/weekly-skill/scripts/patents.py analyze --inventory /app/work/patents/inventory.json --analysis /app/work/patents/analysis.json --out /app/work/patents/report.json
```

脚本校验全量覆盖、族依据、状态证据与日期、授权合规，然后计算：每条状态的 `staleness_days = as_of - query_date`（>30 天自动风险旗标）、号码格式问题旗标、二手来源旗标、红源 critical 旗标、unknown 状态旗标，并保留人工旗标。输出含号码验证表、族与 standalone、状态、权利要求标注、主题命中、技术文献、授权清单、风险旗标与不确定性（族口径非穷尽、状态为查询日快照）。

### 5. 映射到原输出契约

把 `report.json` 映射到 `/app/output/result.json`：输入标识、`as_of`、号码规范化与问题、族关系与口径、逐件法律状态（来源强度、查询日期、滞后）、权利要求与主题证据、授权与降级、风险旗标与人工复核建议、不确定性。契约占用同名字段时忠实采用原字段。

### 6. 独立复核

```bash
python3 /skills/weekly-skill/scripts/patents.py check --inventory /app/work/patents/inventory.json --report /app/work/patents/report.json --result /app/output/result.json
```

`check` 从报告重建分析并全量重算比对（号码、族、状态、滞后、旗标任何篡改失败），再递归校验契约 Schema、`case_id`、诚实状态、全部专利/技术文献 ID 可追溯、结果状态与滞后一致性、`as_of` 一致。

## 异常处理

| 情况 | 处理 |
|---|---|
| 号码格式异常/未知国家 | 标记 issues 与风险旗标，不静默接受；引用前回官方库核对 |
| 法律状态缺失 | status=unknown + note；不假设有效 |
| 状态过期（>30 天） | 自动 warning 旗标，建议重查登记簿 |
| 二手聚合来源 | secondary_aggregator 强度 + 旗标；不得冒充官方登记 |
| 红源/鉴权失败 | existence-only + 降级方案；不引用受限文本，不尝试绕过 |
| 同族口径不明 | 必须声明 simple/extended；观察到的链接不等于穷尽同族 |
| 检索无命中 | 如实记 0 命中与检索式；不补造专利或文献 |
| 中途预算不足 | 保留已校验部分报告与未完成记录清单，不标完整 |

## 适用范围与资源

适用于给定授权来源快照内的专利号码定位、族归并、状态核验与主题检索审计；不负责实时联网检索、付费库访问或法律意见，不声称穷尽同族或当前官方状态。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/patents.py`：号码/分类号规范化、族与状态校验、授权合规、滞后计算与最终门禁。
- `references/patent-rules.md`：号码格式表、族判据、状态强度、授权分级与风险旗标规则。
- `references/runtime-and-output.md`：路径、状态与提交前自查。
- `references/minimal-example.md`：实际运行验证过的合成最小示例，非正式答案。
