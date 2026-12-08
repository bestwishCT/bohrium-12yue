# 最小调用示例（合成示意，非正式案例结果）

数据为合成演示，数字来自对本示例实际运行脚本的输出，不代表任何正式测试案例或测评得分。

## 示例输入 `data.csv`

```csv
id,group,x,y
a1,A,1,10
a2,A,2,12
a3,A,3,11
b1,B,4,15
b2,B,5,17
b3,B,6,16
a1,A,1,10
m1,A,7,NA
```

字典约定：`id` 为主键（末行 a1 为重复导出）；`NA` 为缺失；`x` 记录单位 cm，报告要求 mm。

## 示例计划 `plan.json`

```json
{"case_id": "synthetic-pipeline-001", "steps": [
  {"id": "import", "action": "import", "source": "data.csv"},
  {"id": "clean", "action": "clean", "input": "import", "numeric_columns": ["x", "y"],
   "dedupe_key": ["id"], "dedupe_reason": "同 id 为重复导出，保留首条",
   "convert": {"column": "x", "factor": 10, "from": "cm", "to": "mm",
               "reason": "字典：x 记录为 cm，报告用 mm（1 cm = 10 mm）"}},
  {"id": "stats", "action": "stats", "input": "clean", "value": "y", "group": "group",
   "correlation": {"x": "x", "y": "y"}},
  {"id": "figure", "action": "figure", "input": "clean", "x": "group", "y": "y", "unit": "MPa"},
  {"id": "report", "action": "report", "template": "report.template.md"}]}
```

模板 `report.template.md` 使用占位符：`{{import:n_rows}}`、`{{clean:n_rows_out}}`、`{{stats:overall.mean}}`、`{{stats:groups.A.mean}}`、`{{stats:comparison.p_value}}`、`{{stats:correlation.pearson_r}}`、`{{stats:correlation.required_caveat}}`、`{{figure:elements.0.value}}`。

## 调用

```bash
python3 scripts/pipeline.py run --plan plan.json --out out
python3 scripts/pipeline.py verify --plan plan.json --out out
# 若中途失败：修复后 python3 scripts/pipeline.py run --plan plan.json --out out --resume
```

## 示意输出（实际运行结果节选）

`out/report.md`：

```text
Imported rows: 8. Cleaned rows: 7.
Overall mean of y: 13.5 (SD 2.8809720581775866).
Group A mean: 11.0; group B mean: 16.0.
Welch p: 0.0036022326091040015.
Correlation r(x,y): 0.909123767204656.
Correlation does not imply causation; confounding and reverse causation are not ruled out.
First bar value: 11.0.
```

要点：重复行 a1 被去除并记录保留依据（8→7）；`NA` 归一为空、未参与统计（n_valid=6, n_missing=1）；x 换算留痕 `1 → 10.0`；报告每个数字在 `report.numbers.json` 中有产物来源。`verify` 输出 `{"status": "verified", "steps_verified": 5}` 后方可交付；手改报告中的 13.5 或删一行清洗数据都会被拒绝。