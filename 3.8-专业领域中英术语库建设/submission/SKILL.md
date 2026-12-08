---
name: bilingual-termbase-builder
description: Build, audit and maintain a bilingual Chinese-English scientific terminology library from provided offline source cards - every collected term carries zh/en expressions, subfield, definition, usage boundary and verbatim evidence with locator and read scope; keyword hits alone never establish definitions, insufficient entries go to a pending table with honest reasons, duplicates merge with recorded destinations, and maintenance keeps stable IDs with before/after change records. Use for 术语库建设、中英术语核对、旧表审计、补证与维护, with cases under environment/cases/C0X/input.json (C01 audit / C02 build / C03 maintain) and outputs terms.json, pending.json, sources.json, evidence.json, changes.json, run-log.json, summary.md.
---

# 专业领域中英术语库：积累可靠术语，保留核验依据

## 目标

从给定来源持续搜集、核验、归并和维护中英术语：每条收录术语有稳定 ID、中英表达、子方向、简要定义、使用边界、别名、证据关联与收录状态；无法确认的进待补证表并说明原因；维护保留原始版本与稳定 ID，记录合并去向和修改前后值。不为数量目标编造术语；离线建表不声称联网检索。

## 不可违反的约定

1. 先读 `environment/resources.yaml`、`environment/common/` 契约与当前案例 `environment/cases/C0X/input.json`（C01 旧表审计 / C02 公开建表 / C03 来源核查与维护），再读实际来源卡。本地路径相对 input.json 解析。
2. 每条证据必须是来源卡中的真实原文短引文 + 具体位置 + 实际阅读范围；关键词出现本身不构成定义。
3. 收录（collected）术语至少有一条 definition/usage 级证据，且引文包含其中文或英文表达；只有 keyword_hit 的条目进待补证表。
4. 重复表达归并须记录去向（merge_to）；不得静默删除旧条目；修改须记录 before/after 且 before 与旧表一致。
5. 待补证状态如实区分：missing（未提供）/ unread（已有未读）/ access_failed（访问失败）/ concept_mismatch（概念确实不对应）；不得把访问受限写成概念不对应，也不得因访问受限编造引文。
6. 来源卡与 sources.json 是同一材料的阅读版与结构化版，不重复计数。既有词库作资源须注明版本、来源与使用方式，区分已有/补证/新增。
7. 输出契约七件套写入案例输出目录：terms.json、pending.json、sources.json、evidence.json、changes.json、run-log.json、summary.md；中间文件放 `/app/work`。

## 执行流程

### 1. 读任务与来源

整理 brief（领域、子方向、概念主题、数量目标）、来源清单与来源卡。C01/C03 另读旧表与变更请求。把实际读到的来源卡放入 `/app/work/source-cards/`，sources.json 登记 access 状态与卡路径。

### 2. 候选→证据→概念核对

按 [term-rules.md](references/term-rules.md)：从来源卡语境提取候选术语；为每条候选摘取逐字短引文（definition/usage/keyword_hit 分级）、位置与阅读范围；核对中英概念对应（定义内涵一致，不只是词面对应）；归并重复词形；确定使用边界。证据不足或对应存疑的进 pending 并写明原因与状态。

### 3. 结构硬校验

```bash
python3 /skills/weekly-skill/scripts/termbase.py check \
  --terms /app/work/terms.json --pending /app/work/pending.json \
  --sources /app/work/sources.json --evidence /app/work/evidence.json \
  --cards /app/work/source-cards [--changes /app/work/changes.json --old /app/work/old-terms.json]
```

拒绝：字段缺失；伪造引文（不在来源卡逐字出现）；keyword_hit 冒充定义；引文不含术语表达；重复未归并；待补证无原因或状态非法；未知来源/证据；provided 来源缺卡；维护中静默删条目、合并无去向、无记录修改、before 与旧表不符。

### 4. 组装交付

```bash
python3 /skills/weekly-skill/scripts/termbase.py assemble --input /input/case.json --work /app/work --out /app/output
```

生成七件套；run-log.json 记录步骤、离线条件、实际数量与目标差距；summary.md 汇总待补证与限制。数量未达标时如实说明，不编造凑数。结构检查通过不等于学术核验通过——概念对应判断留证据供复核。

## 异常处理

| 情况 | 处理 |
|---|---|
| 来源未提供/访问失败 | 记 missing/access_failed，相关条目进 pending，不编造引文 |
| 已有来源未读 | 记 unread，不声称已核验 |
| 中英概念不对应 | 记 concept_mismatch 并说明差异，进 pending |
| 同一论文不同入口 | 来源去重，注明同一作品，不重复计数 |
| 数量目标达不到 | 交付实际数量与差距说明 |
| 预算不足 | 交付已完成条目、未完成清单与限制 |

## 适用范围与资源

适用于申报领域内的离线术语建表、审计与维护；领域外问题不回答；联网搜集能力须另行公开验证，本 Skill 不声称已完成联网检索。

- Python 3.9+ 标准库，无网络与第三方依赖。
- `scripts/termbase.py`：check / assemble。
- `references/term-rules.md`：证据分级、概念对应、归并与维护规则。
- `references/output-contract.md`：七件套字段与关联关系。
- `references/minimal-example.md`：合成示意（非正式案例答案）。
