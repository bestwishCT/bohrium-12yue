---
name: incremental-lit-tracking
description: Track new literature across time windows with replayable snapshots - watermark continuity, stable dedup keys, preprint-to-published version chains, late-indexing backfill, retraction/correction notices, alert grouping and suppression, idempotent reruns. Use for 最新文献发现与追踪、topic subscriptions、incremental search alerts、new-arrival dedup、version updates、window boundary handling, and tasks that provide /input/case.json plus /input/task.md and require /app/output/result.json.
---

# 最新文献发现与追踪

## 目标

把"一次主题检索"变成可按时执行、可回放、可幂等重跑的追踪链路：每个时间窗只报告相对上一次快照真正新增的文献，压住重复与误报，区分新发现、版本更新、迟到入库、撤稿/更正，并保留完整增量状态。不做全文阅读、自动综述或未经授权的定时抓取；提醒内容不是科学结论。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`。当前任务的订阅主题、来源、窗口、时区、提醒策略、上一快照和 `output_contract` 优先于通用默认值。
2. 每条本窗抓取的记录都必须有一个显式处置（disposition），不得静默丢弃；无结果、日期缺失、越界都要如实说明。
3. 只引用真实输入中逐字存在的文本作为相关性证据；不得补造文献、入库日期、抓取记录或基准分数。
4. `/app/output/result.json` 必须含正确 `case_id` 和原 `output_contract` 全部字段。
5. 中间文件放 `/app/work`，最终结果放 `/app/output`；尽早保存诚实的部分结果。
6. 窗口是半开区间 `[start, end)`，统一 UTC；窗口起点必须衔接上一水位，缺口或重叠必须显式声明补抓，否则拒绝执行。

## 执行流程

### 1. 盘点订阅、快照与本窗抓取

```bash
python3 /skills/weekly-skill/scripts/tracking.py extract --case /input/case.json --out /app/work/tracking
```

脚本仅依赖 Python 3.9+ 标准库，生成：

- `/app/work/tracking/inventory.json`：订阅配置（窗口已转 UTC）、上一水位与 seen 键表、每条记录的 `record_id`、源路径、去重键（DOI → arXiv 基础号 → 归一化标题，标题仅在与快照年份一致时参与匹配）、版本、入库时间、撤稿/更正标记。
- `/app/work/tracking/relevance.template.json`：逐条相关性模板（`unreviewed` 占位，不是答案）。

核对 `records_source_path`、记录数、窗口与快照和原始输入一致；定位错误用 `--records-path '$.实际路径'` 重跑。对齐后才把 `inventory_verified` 置 `true`；`diff` 拒绝未确认盘点。时间戳必须带时区偏移或 `Z`（纯日期按 UTC 午夜），无时区的时间会被拒绝。

### 2. 先保存可恢复的部分结果

按 `output_contract` 创建 `/app/output/result.json` 骨架：正确 `case_id`、部分完成状态、已盘点窗口与"增量尚未计算"的限制。

### 3. 逐条判定主题相关性

把模板复制为 `/app/work/tracking/relevance.json`，逐条替换：

- `relevance` ∈ `relevant` / `off_topic` / `uncertain`；`off_topic` 与 `uncertain` 必须写理由。
- 每条必须附 `quote`，且在该记录原始 JSON 中逐字出现；伪造引文会被拒绝。
- `uncertain` 会被保守追踪，但提醒标记 `needs_review`，不冒充确定相关。

### 4. 机械计算增量

```bash
python3 /skills/weekly-skill/scripts/tracking.py diff --inventory /app/work/tracking/inventory.json --relevance /app/work/tracking/relevance.json --out /app/work/tracking/increment.json
```

脚本按固定规则给每条记录一个处置：`new`（键未见且入库在窗内）、`version_update`（同一作品更高版本）、`duplicate_suppressed`（键已见且版本不更高）、`late_backfill`（入库早于窗起点但从未见过，单独报告）、`retraction_notice` / `correction_notice`（撤稿/更正，撤稿通知同一作品只提醒一次）、`undated_hold`（日期缺失，留人工复核而不是猜进窗口）、`out_of_window`（入库 ≥ 窗终点，留给下一窗）、`off_topic`。提醒按作品分组，类别优先级 撤稿 > 更正 > 版本更新 > 新增 > 迟到补抓；超过 `max_alerts` 的组进入 `deferred` 清单而不是被丢弃。输出新快照：水位推进到窗终点，seen 键表合并版本与别名。规则详见 [tracking-rules.md](references/tracking-rules.md)。

### 5. 映射到原输出契约

把 `increment.json` 映射到 `/app/output/result.json`：输入标识、窗口与衔接说明、逐条处置与证据、提醒与延迟清单、新快照、计数汇总、不确定性（日期缺失、越界、补抓、uncertain、deferred）。契约占用同名字段时忠实采用原字段。

### 6. 独立复核与幂等重跑

```bash
python3 /skills/weekly-skill/scripts/tracking.py check --inventory /app/work/tracking/inventory.json --increment /app/work/tracking/increment.json --result /app/output/result.json
```

`check` 从增量中重建相关性判定，对整个增量做全量重算比对（处置、提醒、快照、汇总任何篡改都会失败），再递归校验契约 Schema、`case_id`、诚实状态、全部记录 ID 可追溯、结果处置一致性与快照一致性。

幂等性：相同输入重跑 `diff` 字节一致；把 `new_snapshot` 作为下一窗的 `previous_snapshot` 重放同一批抓取，已提醒作品不再产生二次推送，越界记录在下一窗被正常接住。

## 异常处理

| 情况 | 处理 |
|---|---|
| 空窗口 | 合法空增量；水位照常推进，快照保留；不制造文献 |
| 窗口缺口/重叠 | 拒绝执行，除非 `allow_backfill=true` 且在不确定性中记录受影响区间 |
| 日期缺失/不可解析 | `undated_hold` 留人工复核，不猜测入库时间 |
| 时区错位 | 无偏移时间戳直接拒绝；所有比较在 UTC 进行 |
| 撤稿/更正 | 单独通知类别；撤稿通知按作品抑制重复提醒 |
| 限流/来源失败 | 如实记录未完成来源与查询；本窗只基于实际取回的快照计算，不声称完整覆盖 |
| 提醒超量 | 超出 `max_alerts` 的组进入 deferred 清单，不丢弃 |
| 中途预算不足 | 保留已校验部分结果与未完成记录清单，不标完整 |

## 适用范围与资源

适用于给定订阅配置、上一快照与本窗抓取快照的增量识别、去重、版本链合并与提醒抑制；不负责实时联网抓取与调度器本身，不声称全网最新。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/tracking.py`：盘点、窗口/相关性校验、确定性增量计算、快照推进与最终门禁。
- `references/tracking-rules.md`：去重键、窗口与时区、处置规则、提醒策略、快照与回放。
- `references/runtime-and-output.md`：路径、状态与提交前自查。
- `references/minimal-example.md`：实际运行验证过的合成最小示例，非正式答案。
