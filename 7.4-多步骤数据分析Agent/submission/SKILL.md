---
name: multistep-analysis-pipeline
description: Orchestrate a five-step scientific analysis chain (import, clean, stats, figure, report) with per-step checkpoints, sha256-tracked inputs/outputs, failure recovery via --resume, and a verify gate that recomputes every artifact from upstream data. Report numbers are resolved only from real artifacts; missing values are never imputed; row counts are conserved; correlation reports must carry the causality caveat. Use for 多步骤数据分析、分析流水线、数据导入清洗统计出图报告、断点续跑、数字回填与证据链, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 多步骤数据分析 Agent（检查点流水线）

## 目标与边界

把「一批原始表 + 一句需求」推进到可交回的报告：导入 → 清洗 → 统计 → 出图 → 报告五段在同一环境串通，每步有检查点（输入/输出 sha256、行数），失败可定位可续跑，报告数字只从真实产物回填。不做实验设计、复杂统计建模（流水线内置描述统计、两组 Welch 比较与 Pearson 相关；更复杂方法应声明为范围外或另行执行并记录）。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，确认要读哪张表、算到哪列、分组/单位/缺失编码与报告要求，再写执行计划。
2. 缺失值绝不填补或按 0 计入；清洗只允许缺失归一、显式因子单位换算、声明主键去重，全部留痕（原值→新值+理由）。
3. 行数守恒：清洗后行数 + 已记录删除数 = 导入行数；任何静默丢行都会被 `verify` 拒绝。
4. 报告模板占位符 `{{产物id:json指针}}` 只能解析到真实产物；解析失败即失败，不编数字。含相关结果时必须带因果警示句。
5. `/app/output/result.json` 含正确 `case_id` 与原 `output_contract` 全部字段；中间件放 `/app/work`；每步完成即写检查点，尽早保留诚实部分结果。

## 执行流程

### 1. 写执行计划

把案例数据存为 `/app/work/data.csv`（数据库案例先用 sqlite3 导出并记录查询），按 [pipeline-spec.md](references/pipeline-spec.md) 写 `/app/work/plan.json`：

```json
{"case_id": "<案例id>", "steps": [
  {"id": "import", "action": "import", "source": "data.csv"},
  {"id": "clean", "action": "clean", "input": "import", "numeric_columns": ["y"],
   "dedupe_key": ["id"], "dedupe_reason": "同 id 为重复导出，保留首条"},
  {"id": "stats", "action": "stats", "input": "clean", "value": "y", "group": "group"},
  {"id": "figure", "action": "figure", "input": "clean", "x": "group", "y": "y", "unit": "MPa"},
  {"id": "report", "action": "report", "template": "report.template.md"}]}
```

单位换算在 clean 步声明 `convert`（column/factor/from/to/reason）。报告模板用占位符引用产物，如 `{{stats:overall.mean}}`、`{{clean:n_rows_out}}`、`{{figure:elements.0.value}}`；有相关分析时必须包含 `{{stats:correlation.required_caveat}}`。

### 2. 运行与断点续跑

```bash
python3 /skills/weekly-skill/scripts/pipeline.py run --plan /app/work/plan.json --out /app/work/out
# 失败后修根因（改计划/模板/数据口径），再：
python3 /skills/weekly-skill/scripts/pipeline.py run --plan /app/work/plan.json --out /app/work/out --resume
```

每步写产物（`import.json`/`clean.json`/`stats.json`/`figure.json`+`figure.svg`/`report.md`+`report.numbers.json`）并立即更新 `checkpoints.json`。失败时退出非零、记录失败步与真实错误、保留已完成产物；`--resume` 跳过输入输出哈希均未变的已完成步，从第一个失效步重算。空表会在 stats 步诚实失败（不编数字）；缺列、未知动作、无法解析的占位符同样显式失败。

### 3. 全链复核门禁

```bash
python3 /skills/weekly-skill/scripts/pipeline.py verify --plan /app/work/plan.json --out /app/work/out
```

`verify` 逐步重算：import 对照源文件哈希；clean 从 import 重放（静默丢行、凭空补值、换算因子写反都会失败）并检查行数守恒；stats 从 clean 重算全部数字；figure 重渲染比对 sidecar 与 SVG；report 重新解析模板比对 `report.md` 字节与 `report.numbers.json`（手改报告数字会被拒绝）；检查点输出哈希与磁盘一致。

### 4. 映射到输出契约

把通过 verify 的产物映射进 `/app/output/result.json`（正确 `case_id` + 原契约字段），附证据链：各步检查点、清洗留痕、排除/删除计数、报告数字来源表（`report.numbers.json`）、SVG 图件。状态如实：全链完成且 verify 通过才标 complete；部分完成列明失败步、原因与已保留产物。参见 [runtime-and-output.md](references/runtime-and-output.md)。

## 异常处理

| 情况 | 处理 |
|---|---|
| 空表/全列缺失 | stats 步诚实失败，检查点记录进度；不产出虚构报告 |
| 列缺失/类型不符 | 对应步显式报错；修计划而不是改数据迁就 |
| 单位不明 | 不声明 convert；在结果中列为人工确认项 |
| 主键冲突（同键不同值） | 不声明去重；保留全部行并标记冲突 |
| 占位符解析失败 | report 步失败并列出占位符；不编数字 |
| 相关缺因果警示 | report 步失败；模板补警示句 |
| 中途预算不足 | 检查点已逐步落盘；交付部分结果 + 未完成步清单，`--resume` 可续 |
| 数据库连接失败 | 记录真实错误；无数据则诚实失败，不伪造导出 |

## 适用范围与资源

适用于表格数据的五段分析链与证据链复核；内置统计为描述统计、两组 Welch t、Pearson 相关（观察性口径，无因果断言）；图件为零基线均值柱状图（SVG 文本）。多组比较、非参数方法、复杂图型超出内置范围，须声明并另行处理。

- Python 3.9+ 标准库，无第三方依赖、无网络、确定性字节级输出。
- `scripts/pipeline.py`：`run`（含 `--resume`）/ `verify`。
- `references/pipeline-spec.md`：计划语法、各步参数、占位符与检查点语义。
- `references/runtime-and-output.md`：路径、契约映射与自查清单。
- `references/minimal-example.md`：合成示意最小示例（非正式答案）。