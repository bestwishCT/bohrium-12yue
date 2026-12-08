# 覆盖率口径、命中判据、漏检分类与补检规则

本文件定义 `scripts/coverage.py` 实际执行的规则。规则与脚本不一致时以脚本为准并修复文档。

## 1. 分母口径（反"以结果定义分母"）

- 分母来自输入中独立给定的参考集（综述/指南/专家清单/已有系统综述），extract 时计算 SHA-256 冻结哈希；最终门禁复核哈希，参考集不得事后增删改。
- `eligible = reference_total - excluded`。排除仅允许两种：参考条目状态 retracted 且政策 `exclude_retracted=true`；状态 unavailable 且政策 `exclude_unavailable=true`。排除必须写理由，条目仍逐条保留在清单中（反"把没找到当不相关"）。
- `coverage_rate = hit_count / eligible`（四位小数）；`eligible=0` 时为 `null`，绝不写 1.0。
- 参考集纳入理由缺失、标识异常（无 DOI 且归一化标题 <12 字符）记入 `reference_issues` 并进入不确定性。

## 2. 命中判据（逐条机械复核）

- `doi_exact`：参考与 matched 记录的归一化 DOI 非空且一致。
- `title_author_year`：归一化标题一致且 ≥12 字符、年份一致且非空、至少一个共同作者键。
- `manual`：必须写 notes，并附参考侧与记录侧各至少一条逐字证据（quote 在对应原始 JSON 字符串值中逐字出现）。
- matched 指针（run_id + record_id）必须真实存在且归属一致。任何不成立的命中声明都被拒绝（反伪造命中）。

## 3. 漏检分类与证据（反"归因泛泛"）

每条 miss 必须给出：

| 类别 | 含义 | 证据要求 |
|---|---|---|
| synonym_gap | 查询词未覆盖同义表达 | 引所指运行查询式原文，说明缺失的词族 |
| field_restriction | 检索字段过窄 | 引该运行 fields 原文 |
| time_window | 时间窗截断 | 引该运行 time_window 原文；脚本复核参考年份确实落在窗外，否则拒绝 |
| source_not_indexed | 来源库未收录 | 列出检查过的运行与来源，引来源/查询原文 |
| identifier_anomaly | 记录标识异常 | 可引参考侧原文（aspect=reference） |
| other | 其他 | 必须解释并给可定位证据 |

- `examined_runs` 非空且全部已知；每条证据的 run 必须在 examined_runs 中。
- quote 必须在所指 aspect（query/fields/time_window/source）的原文中逐字出现。
- 每条 miss 必须写解释；`stop_rule.residual_miss_count` 必须等于实际 miss 数。

## 4. 补检与停止（反"补检空转"）

- 运行分 `baseline` 与 `supplement` 两个 phase。
- 脚本独立机械计算 baseline 命中集（DOI/标题作者年份），不依赖 Agent 声明。
- 每个 supplement 运行的边际收益 = 经该运行命中、且不在 baseline 机械命中集中的参考条目。
- 零收益运行进入 `no_gain_runs` 与不确定性，明确"没有减少遗漏"；不得把换同义词重跑报告为遗漏下降。
- `stop_rule` 写明停止理由（预算、类别覆盖、残余遗漏解释）。残余遗漏逐条保留归因。

## 5. 确定性与回放

逐条状态按 ref_id 排序；分类计数按键排序；所有输出固定缩进。相同输入重复运行字节一致；`check` 从逐条状态全量重算并比对整个 coverage 文档。
