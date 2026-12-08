# 执行计划语法与检查点语义

## plan.json

```json
{"case_id": "...", "steps": [ {"id": "...", "action": "...", ...}, ... ]}
```

步骤按声明顺序执行；`id` 唯一；除 import/report 外每步用 `input` 指向上游步骤 id。`source`/`template` 路径相对 plan.json 所在目录。

## 各步参数

| action | 必填 | 可选 | 产物 |
|---|---|---|---|
| import | `source`（csv/json） | — | `<id>.json`：columns、rows（原样字符串）、n_rows、source_sha256 |
| clean | `input` | `missing_tokens`、`numeric_columns`（校验存在性）、`dedupe_key`+`dedupe_reason`、`convert`{column,factor>0,from,to,reason} | `<id>.json`：rows、changes（原值→新值+理由）、removed_rows、n_rows_in/out |
| stats | `input`、`value` | `group`、`correlation`{x,y} | `<id>.json`：overall、groups、comparison（两组 Welch）、correlation（causal_claim=false + required_caveat） |
| figure | `input`、`x`、`y`、`unit` | — | `<id>.svg` + `<id>.json` sidecar（逐柱类别/n/均值/几何） |
| report | `template` | — | `report.md` + `report.numbers.json`（每个数字的产物来源与指针） |

清洗语义：缺失编码归一为空并留痕；缺失格不做任何换算/填补；不可解析值原样保留并记录 `skipped_unparseable`；去重按规范化主键（去空格、忽略大小写）保留首条并记录保留行。行数守恒：`n_rows_out + len(removed_rows) == 上游 n_rows`。

## 报告占位符

`{{产物id:json指针}}`，指针按 `.` 逐级深入，列表用整数下标，如 `{{figure:elements.0.value}}`、`{{clean:removed_rows.0.row_index}}`。只允许标量；解析失败、指向对象/列表、产物不存在都会使 report 步失败并列出占位符。含相关结果时渲染文本必须包含 `stats.correlation.required_caveat`（模板中写 `{{stats:correlation.required_caveat}}` 即可）。

## 检查点与续跑

`checkpoints.json` 每步完成即落盘：`{id, action, status, input_sha256, output_sha256, rows_in, rows_out}`。

- `input_sha256`：步骤参数 + 上游产物（import 为源文件字节哈希；report 为模板字节哈希 + 全部上游产物）的规范化 JSON 哈希。
- `output_sha256`：该步全部产物文件字节拼接的哈希。
- `--resume`：仅当检查点 completed、产物文件齐全、输入哈希与当前一致、输出哈希与磁盘一致时跳过；否则从该步重算。产物被篡改会被发现并重算。
- 失败：退出非零，输出 failed_step 与真实错误；已完成产物与检查点保留。

## verify 的复核内容

逐步从上游重算并比对：import↔源文件；clean 重放（丢行/补值/错因子拒绝）+ 行数守恒；stats 全部数字；figure sidecar 数值 + SVG 字节级重渲染；report 模板重解析 ↔ report.md 字节 + numbers 映射；检查点输出哈希 ↔ 磁盘。任何不一致都退出非零。