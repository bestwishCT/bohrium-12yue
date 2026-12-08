# 追踪规则：去重键、窗口、处置、提醒与快照

本文件定义 `scripts/tracking.py` 实际执行的规则。规则与脚本不一致时以脚本为准并修复文档。

## 1. 去重键与版本链

- 键优先级：归一化 DOI（去 doi.org/doi: 前缀、casefold）→ arXiv 基础号（去 `vN` 后缀）→ 归一化标题键（NFKC+casefold+仅字母数字，≥12 字符）→ 记录 ID（兜底，保证唯一）。
- 一条记录可同时携带多个别名键（如 DOI + arXiv 号），用于预印本与正式版的跨形态合并。
- 匹配顺序：先标识符键（DOI/arXiv）精确匹配；仅当无标识符命中时才允许标题键匹配，且必须年份一致且非空，避免同名不同文被误并。
- 版本：显式 `version` 整数优先，其次 arXiv `vN` 后缀，否则 1。同一作品更高版本 → `version_update`；不更高 → `duplicate_suppressed`。

## 2. 窗口与时区

- 半开区间 `[start, end)`，全部转 UTC 比较。时间戳必须带 `Z` 或 ±HH:MM 偏移；纯日期 `YYYY-MM-DD` 按 UTC 午夜；无时区的时间戳拒绝。
- 衔接：非首跑时 `window.start` 必须等于上一快照水位。起点晚于水位 = 缺口（整段漏检），早于水位 = 重叠（重复提醒）；两者都拒绝，除非订阅显式 `allow_backfill=true`，且受影响区间写入不确定性。
- 首跑：无上一水位时以窗起点为基线，seen 为空。
- 入库 ≥ 窗终点的记录处置为 `out_of_window`，不进快照，由下一窗接住。

## 3. 处置判定顺序（每条记录恰好一个）

1. `off_topic`：相关性判为 off_topic（不提醒、不进快照）。
2. `retraction_notice`：状态含 retract；若该作品撤稿已在先前窗口提醒过（快照 `retracted_alerted`）则改判 `duplicate_suppressed`。
3. `correction_notice`：状态含 corrigendum/erratum/correction。
4. `undated_hold`：入库日期缺失或不可解析；留人工复核，不提醒。
5. `out_of_window`：入库 ≥ end。
6. 键已见：版本更高 → `version_update`，否则 `duplicate_suppressed`。
7. 键未见且入库 < start → `late_backfill`（迟到入库，单独计数与提醒）。
8. 其余 → `new`。

`uncertain` 相关性按保守原则照常追踪，但提醒带 `needs_review=true`。

## 4. 提醒策略

- 按作品（work_key）分组：同一作品的多条记录合并为一条提醒，类别取组内最高优先级：撤稿 > 更正 > 版本更新 > 新增 > 迟到补抓。
- 组排序：类别优先级 → 入库时间 → work_key，全部确定性。
- `max_alerts`（整数 ≥0）：前 N 组成为提醒，其余进入 `deferred` 清单（保留全部信息，不丢弃）。0 表示全部延迟。
- 重复、越界、日期缺失、off_topic 不产生提醒。

## 5. 快照与回放

- 新快照水位 = 窗终点。seen 条目含 `key, aliases, id_keys, version, year, retracted_alerted, first_seen_window`。
- 进入快照的处置：new/version_update/late_backfill/duplicate_suppressed/retraction_notice/correction_notice（off_topic、undated_hold、out_of_window 不进）。
- 版本取最大值，别名与标识符键取并集，年份保留首个非空值。
- 回放：任意一次增量都可由（订阅配置 + 上一快照 + 本窗抓取 + 相关性判定）完全重算；`check` 即执行该重算并逐字段比对。
- 幂等：相同输入重跑字节一致；以新快照为上一快照重放同批抓取，不产生二次推送。

## 6. 诚实边界

本链路只对"实际取回的本窗快照"负责。来源限流、改版、未授权抓取造成的缺口必须如实记录；不得声称全网最新或补造入库时间。
