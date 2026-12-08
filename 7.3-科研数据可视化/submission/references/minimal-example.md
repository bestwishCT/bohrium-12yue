# 最小调用示例（合成示意，非正式案例结果）

数据为合成演示，数字来自对本示例实际运行脚本的输出，不代表任何正式测试案例或测评得分。

## 示例输入 `data.csv`

```csv
group,y
A,10
A,12
B,15
B,17
B,NA
```

## 示例规格 `spec.json`

```json
{"chart": "bar", "x": "group", "y": "y", "aggregate": "mean", "error": "sd", "unit": "MPa"}
```

## 调用

```bash
python3 scripts/figures.py plan --data data.csv \
  --params plan-params.json --out plan.json   # {"x":"group","y":"y","purpose":"comparison"}
python3 scripts/figures.py plot --data data.csv --spec spec.json --out fig.svg
python3 scripts/figures.py check --data data.csv --spec spec.json \
  --svg fig.svg --sidecar fig.data.json
```

## 示意输出（实际运行结果节选）

`fig.data.json`：

```json
{
  "excluded_rows": 1,
  "elements": [
    {"category": "A", "n": 2, "value": 11.0, "error": {"low": 9.5858, "high": 12.4142}},
    {"category": "B", "n": 2, "value": 16.0, "error": {"low": 14.5858, "high": 17.4142}}
  ]
}
```

`fig.svg` 为纯文本 SVG：零基线柱、y 轴标目 `y (MPa)`、误差线定义 `Error bars: +/-1 SD (sample standard deviation)`、图注 `Bars: mean of y [MPa] by group; N=5 rows, 1 excluded (missing/invalid); ...`。`NA` 行被排除并计数，没有画成 0。

`check` 输出 `{"status": "checked", "elements_verified": 2, "excluded_rows": 1}` 后方可交付。若把某根柱的 SVG 高度放大、或把 sidecar 的 value 改成别的数，`check` 会拒绝。