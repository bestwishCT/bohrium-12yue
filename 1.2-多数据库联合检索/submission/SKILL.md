---
name: multi-db-union-search
description: Orchestrate multi-database literature search responses into one deduplicated, field-normalized merged record set with per-field source provenance, explicit conflict resolution, coverage-gap reporting and honest failure degradation. Use for 多数据库联合检索、cross-database dedup、field mapping、merge conflicts、coverage comparison、search09-style multi-source responses, and tasks that provide /input/case.json plus /input/task.md and require /app/output/result.json.
---

# 多数据库联合检索

## 目标

把多个学术数据库的原始响应归并成一份不重复、字段可用、逐字段可回溯的联合记录集，并明确说出哪些库、哪些字段没有覆盖。不做绕过服务限制的抓取，不做单库全文阅读，不把未经授权的数据汇总到未批准服务。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际关联材料。当前任务给定的库集合、查询、字段映射要求、取值优先级和 `output_contract` 优先于本 Skill 的通用默认值。
2. 每条原始响应记录都必须进入且仅进入一个归并簇；不得静默丢弃任何库的任何记录。
3. 只引用真实输入中逐字存在的文本作为证据。不得补造文献、响应、查询执行记录或基准分数。
4. `/app/output/result.json` 必须含正确 `case_id` 和原 `output_contract` 的全部字段，保持其字段名、类型、枚举和嵌套结构。
5. 中间文件放 `/app/work`，最终结果放 `/app/output`。尽早保存诚实的部分结果，再增量完善。
6. 库不可用、限流、字段缺失是必须报告的覆盖缺口，不是可以吞掉的异常。

## 执行流程

### 1. 盘点各库响应

读取任务的研究问题、要求检索的库集合、各库实际执行的查询与状态、字段口径和输出契约。然后运行：

```bash
python3 /skills/weekly-skill/scripts/federation.py extract --case /input/case.json --out /app/work/federation
```

脚本仅依赖 Python 3.9+ 标准库，生成：

- `/app/work/federation/inventory.json`：每个库的名称、状态、查询、记录数、源路径；每条记录的 `record_id`（`库名#序号`）、原始 JSON、归一化字段（标题键、DOI 键、作者、年份、期刊、类型、URL）和缺失字段清单；启发式重复候选组。
- `/app/work/federation/merge.template.json`：每条记录一个单记录簇的起点模板，不是可提交答案。

立即核对 `db_source_path`、库数量、每库记录数与原始输入一致。启发式定位错误时用 `--db-path '$.实际路径'` 重跑，或手工建立同结构 inventory；不得修改原输入迁就脚本。逐条对齐后才把 `inventory_verified` 改为 `true`；`merge` 会拒绝未确认盘点。

### 2. 先保存可恢复的部分结果

按当前案例 `output_contract` 创建 `/app/output/result.json` 骨架：正确 `case_id`、契约允许的部分完成状态、已完成的库盘点和"归并尚未完成"的限制。之后每步更新。

### 3. 填写去重与冲突裁定

阅读 [merge-rules.md](references/merge-rules.md)。把模板复制为 `/app/work/federation/decisions.json` 并填写：

- `field_priority`：全部输入库名的一个排列，表示字段取值优先级；任务已指定优先级时照抄任务。
- `clusters`：把每条记录划入唯一簇。`basis` 只能是 `single_record`（单条）、`doi_exact`（≥2 条且归一化 DOI 完全一致）、`title_author_year`（≥2 条且归一化标题 ≥12 字符一致、年份一致、至少一个共同作者）、`manual`（≥2 条，必须写 `notes` 和逐字证据）。脚本会机械复核每种 basis 的成立条件，不满足即拒绝。
- `conflict_resolutions`：簇内身份字段（title/authors/year/venue/doi/type）出现多个不同取值即冲突，必须逐条裁定：`chosen_value` 必须是某个成员的真实取值；`rule=source_priority` 时必须取优先级最高库的值；`rule=manual` 必须写理由。未裁定冲突会被拒绝。
- 证据 `quote` 必须在所引成员记录的原始 JSON 中逐字出现；伪造引文会被拒绝。

### 4. 机械归并

```bash
python3 /skills/weekly-skill/scripts/federation.py merge --inventory /app/work/federation/inventory.json --decisions /app/work/federation/decisions.json --out /app/work/federation/merged.json
```

脚本按优先级和裁定合并每个字段，为每个字段保留 `provenance`（成员记录 ID、库名、源路径、原始键名），区分 `filled` 与 `missing`（所有来源都没有该字段），输出覆盖报告：每库状态/查询/字段覆盖、每字段填充率与提供库、仅单库收录的簇、失败库及其未完成的查询。记录按归一化标题和簇 ID 确定性排序；重复运行字节一致。

### 5. 映射到原输出契约

把 `merged.json` 映射到 `/app/output/result.json`，不是盲目改名。结果至少反映：

- 正确输入标识、每个簇的成员、去重依据、逐字段取值与 provenance。
- 冲突裁定记录（候选值、选中值、规则、理由）。
- 覆盖报告与缺口：失败库、缺失字段、仅单库收录的文献；未完成部分如实列出。
- 运行状态与不确定性。

若原契约占用同名字段，忠实采用原字段和允许值。全量审计可另存 `/app/output/merge-audit.json`，前提是契约要求或允许。

### 6. 独立复核

```bash
python3 /skills/weekly-skill/scripts/federation.py check --inventory /app/work/federation/inventory.json --merged /app/work/federation/merged.json --result /app/output/result.json
```

`check` 不依赖 decisions 文件：它对照原始 inventory 重验每个簇的成员划分、basis 条件、provenance 指针与取值、冲突集合、覆盖报告重算和汇总计数，再递归校验 `output_contract` JSON Schema、`case_id`、诚实状态、结果对全部簇 ID 和全部原始记录 ID 的可追溯性，以及结果内 `merged_records` 与已验证归并的一致性。有警告时必须人工补核，不得把警告解释为全部语义已机器证明。

## 异常处理

| 情况 | 处理 |
|---|---|
| 某库失败/限流/超时 | 保留该库条目与实际状态、查询，写入 `failed_databases` 和缺口说明；不伪造其结果 |
| 全部输入为空 | 返回合法空记录集与空覆盖报告，状态诚实，不制造文献 |
| 字段在所有库缺失 | 标 `missing` 并进入不确定性；区分"缺失"与"未知" |
| DOI/年份/作者冲突 | 显式裁定后才能归并；无法裁定时保持单记录簇并说明 |
| 标识符格式异常 | 归一化后仍不一致的不得用 `doi_exact`；改用 manual 并给证据或保持独立 |
| 中途预算不足 | 保留已校验部分结果、未完成簇和具体限制，不标完整 |

## 适用范围与资源

适用于已取回的多库响应快照的归一、去重、合并与覆盖比较；不负责实时联网检索、绕过访问控制或全文阅读，不声称全局召回。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/federation.py`：盘点、去重/冲突校验、确定性合并、覆盖报告与最终门禁。
- `references/merge-rules.md`：字段映射表、归一化规则、去重判据、冲突消解与覆盖口径。
- `references/runtime-and-output.md`：路径、状态、契约核验与提交前自查。
- `references/minimal-example.md`：明确标注为合成示意的最小输入、调用和输出，非正式答案。
