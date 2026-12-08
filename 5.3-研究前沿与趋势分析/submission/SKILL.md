---
name: snapshot-trend-frontier-analysis
description: Analyze research fronts and trends on a fixed literature snapshot with recomputable yearly and window statistics, explicit year-basis handling, evidence-bound topic assignments and evolution claims, phase representatives selected by declared criteria instead of citation rank alone, and research-gap claims that require exclusion evidence rather than search misses. Use for 研究前沿、趋势分析、主题演化、时间切片统计、代表性工作、研究空白识别、frontier analysis、trend analysis, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 研究前沿与趋势分析：可复算统计与有边界的判断

## 目标

回答"现在做到哪、往哪走、哪里还空着"：趋势由可复算的年度/时间窗分布支撑；演化说清"什么时候、因为什么变化"；代表作覆盖各阶段且口径可说明；空白有排除依据而不是检索遗漏。不把检索前几条当"前沿"、不把关键词热度当"趋势"、不把"没检索到"当"空白"。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际关联材料；当前案例的问题、来源范围与 `output_contract` 优先。
2. 只引用真实输入中的连续原文；不得补造文献、年份、被引数或统计值。
3. 每个来源都有主题归属（或写明不归属理由）；无年份来源单列，不进入年度统计，也不得冒充有年份证据。
4. 趋势论断必须引用脚本重算的统计值，且文中数字与统计一致；演化论断须跨来源、跨年份证据；空白论断须写排除依据。
5. `/app/output/result.json` 含正确 `case_id` 与原 `output_contract` 全部字段；中间文件放 `/app/work`，最终结果放 `/app/output`，尽早保存诚实部分结果。
6. 有限快照不得声称全局召回、穷尽或"尚无人研究"；脚本拒绝这类绝对化表述（明确否定的边界声明除外）。

## 执行流程

### 1. 盘点来源与年份

```bash
python3 /skills/weekly-skill/scripts/trend_analysis.py extract --case /input/case.json --out /app/work/trend
```

生成 `/app/work/trend/inventory.json`（来源、定位、解析年份、年份口径 `year_basis`、元数据缺口）。逐条核对 `sources_path`、全部 ID 与总数后设 `sources_verified=true`；定位错误传 `--sources-path` 或手工建同结构盘点。未确认盘点被拒绝。同时按契约创建结果骨架。

### 2. 主题、阶段、代表作与论断

阅读 [trend-method.md](references/trend-method.md)，写 `/app/work/trend/analysis.json`：

- `topics`：`topic_id、canonical_term、aliases、definition`；显式处理同义词与术语漂移，避免把换说法当新主题。
- `assignments`：每个来源一条，`source_id、topic_ids、field、quote`（逐字）；不归属须写 `reason`。
- `phases`：`phase_id、name、start_year、end_year、basis、evidence`；阶段必须无重叠、无缺口地覆盖观测年份范围，边界依据写明。
- `representatives`：每个阶段至少一篇代表作（或 `phases_without_representative` 写理由）；`criterion` 取 `method_first/milestone/snapshot_most_cited/other`，写 `rationale` 与逐字证据；来源年份必须落在阶段内；不得全部只用被引排序。
- `claims`：`claim_id、kind、text、evidence、uncertainty`，按类型附加字段：
  - `trend`：`stat_refs`（`path+value`，如 `windows.W1.count`、`yearly.2020`、`growth.W1->W2.delta`）；值必须等于重算统计并出现在文中；文中其他数字必须是观测年份或窗口大小。
  - `evolution`：`from_term、to_term、why`；证据来自至少两个不同来源且跨至少两个年份。
  - `gap`：`gap_type`（unresolved_problem/method_failure/evidence_conflict）+ `exclusion_basis`（查了什么、按什么条件排除）+ 指出问题未决的逐字证据。
  - `representative`：必须引用已声明的代表作；`synthesis`：至少一条证据。

### 3. 重算统计并机械校验

```bash
python3 /skills/weekly-skill/scripts/trend_analysis.py analyze --inventory /app/work/trend/inventory.json --analysis /app/work/trend/analysis.json --out /app/work/trend/audit.json --window 3
```

`--window` 为时间窗年数（默认 3，必须 ≥1）。脚本重算年度计数、窗口计数、主题占比与窗口间增长率，拒绝：编造来源、非逐字引文、归属漏项、统计值不符、无统计支撑的趋势数字、单来源/单年份演化、无排除依据的空白、阶段外或无年份代表作、纯被引排序、阶段重叠/缺口、绝对化断言。修真实判断，不绕校验。

### 4. 映射契约并终检

把审计映射到 `/app/output/result.json`（标准结构：`case_id、status、scope_statement、stats、topics、assignments、phases、representatives、phases_without_representative、claims、uncertainty`），论断保留逐字引文。然后：

```bash
python3 /skills/weekly-skill/scripts/trend_analysis.py check --inventory /app/work/trend/inventory.json --audit /app/work/trend/audit.json --result /app/output/result.json
```

再逐项核对 [runtime-and-output.md](references/runtime-and-output.md)。`check` 重验：结果统计与重算完全一致、各节 ID 与审计一致、论断内嵌逐字回链、趋势统计仍匹配、来源可追溯、递归 JSON Schema、诚实状态。非标准契约给出警告，须人工补核。

## 异常处理

| 情况 | 处理 |
|---|---|
| 来源为空 | 合法空统计与空论断，状态诚实，不制造趋势 |
| 年份缺失 | 单列 undated，不进入年度统计；不得用作阶段代表作 |
| 年份口径混杂 | 用 `year_basis` 记录在线/见刊/预印本口径，统计附口径计数并说明影响 |
| 主题严重歧义 | 在 definition/aliases 中显式归并规则；同名异义分开建主题 |
| 文献量爆炸 | 保持全量归属；统计由脚本重算，不手工估数 |
| 证据冲突 | 以 gap(evidence_conflict) 或 synthesis 并列双方并说明 |
| 预算不足 | 保留已校验部分结果与未完成清单，不标为完整 |

## 适用范围与资源

适用于给定有限文献快照上的趋势与前沿组织；不声称覆盖整个领域、实时检索或全局被引排序。

- Python 3.9+ 标准库，无网络、无第三方依赖，输出确定性。
- `scripts/trend_analysis.py`：`extract / analyze / check`。
- `references/trend-method.md`：口径约定、主题归并、阶段与代表作判据、空白判据。
- `references/runtime-and-output.md`：路径、状态、契约与自查。
- `references/minimal-example.md`：合成示意最小示例，非正式答案。
