---
name: protocol-frozen-systematic-review
description: Run a reproducible systematic literature review on a fixed snapshot - freeze a versioned protocol with executable searches and clause-based inclusion/exclusion criteria, keep two-round screening records with verbatim exclusion evidence, appraise included studies on an anchored quality scale with deterministic grades, and synthesize claims that back-link to included evidence while reporting conflicts and bounded gaps. Use for 系统性文献综述、systematic review、纳排标准、筛选记录、质量评价、PRISMA 流程、证据回链, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 系统性文献综述：冻结方案、两轮筛选与可复核综合

## 目标

把综述做成别人能沿走一遍的流程：研究问题 → 检索式与方案 → 条款化纳排 → 题录/全文两轮筛选留痕 → 质量评价 → 带证据回链的结论、冲突与空白。纳入集与计数可重算；纳排标准不得中途放宽；每条论断回链到纳入证据的逐字原文。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际关联材料。当前案例的问题、来源范围与 `output_contract` 优先于本 Skill 默认值。
2. 只引用真实输入中的连续原文；不得补造文献、检索命中、筛选记录或基准分数。
3. 方案（检索式+纳排条款+质量量表+冲突规则）在筛选开始时按内容哈希冻结。中途修改会被后续步骤拒绝；确需修订必须换版本号并重新筛选或记录正式修正。
4. 每个来源两轮都有去向；排除必须引用方案中的排除条款并给逐字证据；全文纳入必须 `fulltext_available=true`。
5. `/app/output/result.json` 含正确 `case_id` 与原 `output_contract` 全部字段，保持字段名、类型、枚举与嵌套。
6. 中间文件放 `/app/work`，最终结果放 `/app/output`；尽早保存诚实部分结果。
7. 有限快照不得声称全局召回、穷尽或"尚无人研究"；脚本拒绝这类绝对化表述（明确否定的边界声明除外）。

## 执行流程

### 1. 盘点来源

```bash
python3 /skills/weekly-skill/scripts/systematic_review.py extract --case /input/case.json --out /app/work/sr
```

生成 `/app/work/sr/inventory.json`。逐条核对 `sources_path`、全部 ID 与总数后把 `sources_verified` 设为 `true`；定位错误时传 `--sources-path '$.input.sources'` 或手工建立同结构盘点。未确认盘点被所有后续命令拒绝。

### 2. 先写方案，再保存部分结果

按 [review-protocol.md](references/review-protocol.md) 写 `/app/work/sr/protocol.json`：`research_question、version、conflict_rule、searches[]（database/fields/query/date_range/language_limits/intent/executed/search_date）、criteria[]（clause_id/type/rule/唯一 priority）、quality_scale（≥2 维度带锚点、score_min<score_max）`。给定但未执行的检索标 `executed:false`。同时按契约创建 `/app/output/result.json` 骨架。

### 3. 两轮筛选留痕

写 `/app/work/sr/screening.json`，每个来源一条：

- `round1`（题录级）：`include/exclude`；排除必须写排除条款 `clause_id`、`field+quote`（逐字）与 `reason`。
- `round2`（全文级）：round1 排除者必须 `not_applicable`；其余 `include/exclude/pending`。纳入须引用纳入条款、`fulltext_available:true` 与逐字证据；排除须引用排除条款与逐字证据；待定必须写 `gap`（缺什么信息、如何补）。

```bash
python3 /skills/weekly-skill/scripts/systematic_review.py screen --inventory /app/work/sr/inventory.json --protocol /app/work/sr/protocol.json --screening /app/work/sr/screening.json --out /app/work/sr/screening-audit.json
```

脚本重算 PRISMA 式计数（identified/round1_excluded/round2_excluded/pending/included）并冻结 `protocol_hash`。漏项、无条款排除、伪造引文、仅凭题录纳入都会被拒绝。

### 4. 质量评价

对每个纳入研究写 `/app/work/sr/quality.json`：`source_id、scores（逐维整数，范围来自量表）、evidence（逐字引文）、grade、note（等级如何影响结论）`。等级必须等于按声明规则从分数确定性计算的等级（0..3 量表：均值≥2.5 high，≥1.5 moderate，否则 low）。

```bash
python3 /skills/weekly-skill/scripts/systematic_review.py quality --inventory /app/work/sr/inventory.json --protocol /app/work/sr/protocol.json --screening /app/work/sr/screening-audit.json --quality /app/work/sr/quality.json --out /app/work/sr/quality-audit.json
```

方案哈希不一致（中途改标准）、给排除研究评价、分数越界、等级与分数不符都会失败。

### 5. 综合结论

写 `/app/work/sr/synthesis.json`：`claims[]（claim_id/text/kind=finding|conflict|gap/evidence/quality_note/uncertainty）、flow、scope_statement`。论断证据只能来自纳入集；冲突论断须两个不同纳入来源；空白论断须写 `search_scope`（限定范围的排除依据）；`flow` 必须与筛选重算一致。

```bash
python3 /skills/weekly-skill/scripts/systematic_review.py synthesize --inventory /app/work/sr/inventory.json --screening /app/work/sr/screening-audit.json --quality /app/work/sr/quality-audit.json --synthesis /app/work/sr/synthesis.json --out /app/work/sr/review-audit.json
```

### 6. 映射契约并终检

把审计映射到 `/app/output/result.json`（标准结构：`case_id、status、protocol_version、protocol_hash、flow、screening_records、included_records、pending_records、excluded_records、quality_assessments、claims、scope_statement、uncertainty`），论断条目保留逐字引文。然后：

```bash
python3 /skills/weekly-skill/scripts/systematic_review.py check --inventory /app/work/sr/inventory.json --screening /app/work/sr/screening-audit.json --quality /app/work/sr/quality-audit.json --review /app/work/sr/review-audit.json --result /app/output/result.json
```

再逐项核对 [runtime-and-output.md](references/runtime-and-output.md)。`check` 重验：方案哈希、flow 一致、筛选全量覆盖与决定一致、纳入集一致、等级一致、论断 ID 与逐字回链、来源可追溯、递归 JSON Schema、诚实状态。非标准契约给出警告，须人工补核。

## 异常处理

| 情况 | 处理 |
|---|---|
| 来源为空 | 合法空流程与空结论，状态诚实，不制造文献 |
| 检索为空/数据库不可用 | 记录真实空返回或未执行状态；不声称查过未查的库 |
| 全文不可得 | round2 待定并写 gap；不得仅凭题录纳入 |
| 纳排条款冲突 | 按方案 conflict_rule 与 priority 裁定；无法裁定则待定 |
| 纳入证据互相矛盾 | conflict 论断并列双方，写明质量差异与取舍 |
| 术语歧义 | 在检索式同义词与条款规则中显式处理并记录 |
| 预算不足 | 保留已校验部分结果与未完成清单，不标为完整 |

## 适用范围与资源

适用于给定有限题录/全文快照上的可复核系统综述流程；不替代双人独立筛选的全部人工判断，不声称实时数据库接入或全局无遗漏。

- Python 3.9+ 标准库，无网络、无第三方依赖，输出确定性。
- `scripts/systematic_review.py`：`extract / screen / quality / synthesize / check`。
- `references/review-protocol.md`：方案模板、条款写法、量表锚点与等级规则。
- `references/runtime-and-output.md`：路径、状态、契约与自查。
- `references/minimal-example.md`：合成示意最小示例，非正式答案。
