---
name: coverage-gap-analysis
description: Measure search coverage against a frozen independent reference set, mechanically verify every claimed hit, attribute every miss to a concrete query/field/window/source with verbatim evidence, and audit the marginal gain of supplemental runs. Use for 检索覆盖率与遗漏分析、known-item recall、miss attribution、supplemental search evaluation、reference-set alignment, and tasks that provide /input/case.json plus /input/task.md and require /app/output/result.json.
---

# 检索覆盖率与遗漏分析

## 目标

针对给定参考集完成"算覆盖—列漏检—做补检"的闭环：分母来自冻结的独立参考集而不是检索结果自身；每条命中可机械复核；每条漏检指认到具体查询式、字段、时间窗或来源；补检的边际收益被如实计量，空转补检被点名。不替代数据库接入、全文阅读或系统综述正式纳排。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`。当前任务的参考集、检索运行记录、分母政策和 `output_contract` 优先于通用默认值。
2. 分母 = 冻结参考集（减去政策允许的显式排除）；绝不用检索结果反推应检文献。空参考集的覆盖率是 `null`，不是 100%。
3. 参考集中每一条都必须有 hit/miss/excluded 之一的显式状态；未命中不得被划掉，必须归因。
4. 命中声明必须经得起机械复核（DOI/标题作者年份），人工裁决必须附两侧逐字证据；漏检归因必须附指向真实查询/字段/窗口/来源的逐字证据。不得补造命中、归因或基准分数。
5. `/app/output/result.json` 必须含正确 `case_id` 和原 `output_contract` 全部字段。
6. 中间文件放 `/app/work`，最终结果放 `/app/output`；尽早保存诚实的部分结果。

## 执行流程

### 1. 冻结参考集并盘点检索运行

```bash
python3 /skills/weekly-skill/scripts/coverage.py extract --case /input/case.json --out /app/work/coverage
```

脚本仅依赖 Python 3.9+ 标准库，生成：

- `/app/work/coverage/inventory.json`：参考集逐条（ref_id、源路径、归一化标识、状态、纳入理由缺口提示）及其 SHA-256 冻结哈希；每次检索运行（run_id、phase=baseline/supplement、来源、查询式、检索字段、时间窗、返回记录及其标识）；分母政策。
- `/app/work/coverage/hitmatrix.template.json`：逐条命中矩阵模板（`unreviewed` 占位，不是答案）。

核对参考集条数、每条 ref_id、运行数与查询式和原始输入一致；定位错误用 `--ref-path` / `--runs-path` 显式重跑。对齐后才把 `inventory_verified` 置 `true`；`assess` 拒绝未确认盘点。参考集一经冻结不得增删改；哈希会在最终门禁复核。

### 2. 先保存可恢复的部分结果

按 `output_contract` 创建 `/app/output/result.json` 骨架：正确 `case_id`、部分完成状态、已冻结分母与"命中矩阵尚未完成"的限制。

### 3. 逐条填写命中矩阵

把模板复制为 `/app/work/coverage/hits.json`，阅读 [coverage-rules.md](references/coverage-rules.md) 后逐条填写 `entries`：

- `hit`：`matched = {run_id, record_id, method}`。`doi_exact` 与 `title_author_year` 由脚本对照真实返回记录机械复核，不成立即拒绝；`manual` 必须写 notes 并附参考侧与记录侧各至少一条逐字证据。
- `miss`：`category ∈ synonym_gap / field_restriction / time_window / source_not_indexed / identifier_anomaly / other`；`examined_runs` 列出实际检查过的运行；`evidence` 的 quote 必须在所指运行的查询式/字段/时间窗/来源中逐字出现（identifier_anomaly 可引参考侧原文）；`time_window` 归因会被对照真实窗口复核，参考年份在窗内即拒绝。必须写解释。
- `excluded`：仅当参考条目状态为 retracted/unavailable 且分母政策允许；必须写排除理由，条目仍保留在清单中。
- `stop_rule`：写明何时停止补检及理由；`residual_miss_count` 必须等于实际漏检数。

### 4. 机械计算覆盖率与补检收益

```bash
python3 /skills/weekly-skill/scripts/coverage.py assess --inventory /app/work/coverage/inventory.json --hits /app/work/coverage/hits.json --out /app/work/coverage/coverage.json
```

输出：分母（总数/排除/合格/政策/冻结哈希）、覆盖率与遗漏率（四位小数）、逐条命中状态与证据、漏检分类计数、补检审计（每个 supplement 运行的新增命中、零收益运行名单）、停止规则与不确定性。零收益补检被明确标记，不得被报告为"遗漏已下降"。

### 5. 映射到原输出契约

把 `coverage.json` 映射到 `/app/output/result.json`：输入标识、冻结分母与口径、覆盖率、逐条命中/漏检/排除及证据、漏检分类、补检边际收益、残余遗漏解释、不确定性与已完成/未完成部分。契约占用同名字段时忠实采用原字段。

### 6. 独立复核

```bash
python3 /skills/weekly-skill/scripts/coverage.py check --inventory /app/work/coverage/inventory.json --coverage /app/work/coverage/coverage.json --result /app/output/result.json
```

`check` 复核冻结哈希、从逐条状态全量重算覆盖率/归因/补检收益并逐字段比对（任何篡改失败），再递归校验契约 Schema、`case_id`、诚实状态、全部 ref_id 可追溯、结果逐条状态与分母/覆盖率一致性。

## 异常处理

| 情况 | 处理 |
|---|---|
| 参考集为空 | 分母为 0，覆盖率 `null`，合法空交付；不报 100% |
| 参考含撤稿/无法获取 | 按政策显式排除或保留为 miss/excluded 并说明；不得静默删除 |
| 参考标识异常（无 DOI、标题过短） | 记入 reference_issues；命中需 manual 双侧证据 |
| 检索运行无返回 | 该运行如实记 0 条；相关漏检归因到来源/查询并给证据 |
| 补检零收益 | 进入 no_gain_runs 与不确定性；停止规则说明残余遗漏 |
| 来源超时/字段变更 | 记录实际运行状态；未执行的查询不得冒充已执行 |
| 中途预算不足 | 保留已校验部分矩阵与未完成 ref 清单，不标完整 |

## 适用范围与资源

适用于给定参考集与检索运行快照的覆盖率测量、漏检归因与补检审计；不负责实时数据库接入，不声称参考集之外的全局召回。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/coverage.py`：参考集冻结、命中机械复核、漏检归因校验、覆盖率与补检收益计算、最终门禁。
- `references/coverage-rules.md`：分母口径、命中判据、漏检分类与证据要求、补检与停止规则。
- `references/runtime-and-output.md`：路径、状态与提交前自查。
- `references/minimal-example.md`：实际运行验证过的合成最小示例，非正式答案。
