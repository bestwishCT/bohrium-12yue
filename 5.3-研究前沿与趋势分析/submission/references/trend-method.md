# 趋势分析方法与判据

## 1. 时间口径

- 年份从输入字段解析（year/publication_year/published_year/年份）；无法解析的来源进入 `undated_source_ids`，不进入年度统计。
- `year_basis` 记录在线发表 / 见刊 / 预印本等口径；统计输出 `year_basis_counts`，结论须说明口径对趋势的影响（如预印本抬升早期年份）。
- 时间窗 `--window N`（N≥1）从最早观测年份起连续切分；窗口计数、主题占比与相邻窗口增长率由脚本重算，不手工估数。
- 区分离散波动与拐点：单年起伏不构成趋势论断；趋势论断必须引用可复算统计值。

## 2. 主题归并与演化

- 每个主题写 `canonical_term + aliases + definition`；同义词归并到同一主题，避免把术语换说法当"新兴主题"。
- 同名异义拆成不同主题并在 definition 中区分。
- 每个来源归属至少一个主题（逐字证据），或写明不归属理由。
- 演化论断必须写 `from_term / to_term / why`，并用至少两个不同来源、跨至少两个年份的逐字证据说明"什么时候、因为什么变化"。

## 3. 阶段与代表性工作

- 阶段 `start_year..end_year` 必须无重叠、无缺口地覆盖观测年份范围；`basis` 写明边界依据（如某方法首创、某范式转移）。
- 每阶段至少一篇代表作，或显式 `phases_without_representative` 说明原因。
- 代表作 `criterion`：`method_first`（方法首创）/ `milestone`（里程碑）/ `snapshot_most_cited`（快照内被引，需输入提供被引数据）/ `other`。不得全部只用被引排序，避免遗漏长尾方法首创。
- 代表作来源年份必须落在阶段内；无年份来源不能代表有年份阶段。

## 4. 研究空白判据

空白不是"没检索到"。合法空白类型：

- `unresolved_problem`：被反复提出但未被可靠解决；须有指出问题未决的逐字证据。
- `method_failure`：方法在特定对象/尺度上失效；须有失效证据。
- `evidence_conflict`：证据冲突未决；须并列双方。

每类都必须写 `exclusion_basis`：在什么检索范围、按什么条件排除后仍认定空白。禁止"尚无人研究/国际首创/填补空白"式全局断言。

## 5. 论断与统计回链

- `trend` 论断用 `stat_refs`（path+value）回链重算统计，值必须相等并出现在文中；文中其他数字只能是观测年份或窗口大小。
- 可用统计路径示例：`yearly.2020`、`windows.W1.count`、`windows.W1.topics.T2`、`growth.W1->W2.delta`、`growth.W1->W2.rate`、`topic_yearly.T2.2021`、`dated_count`、`source_count`。
- 每条论断至少一条逐字证据；`uncertainty` 写明边界与仍需人工核验处。
