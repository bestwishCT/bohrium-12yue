# 标定、读数与证据分级格式

## calibration.json

```json
{
  "case_id": "来自输入",
  "output_contract": {"required": ["...案例原样..."]},
  "figures": [{
    "figure_id": "F1", "image_file": "实际图片文件名", "subfigure": "a",
    "axes": {
      "x": {"type": "linear", "label": "Wavelength", "unit": "nm",
            "ticks": [{"pixel": 100, "value": 400}, {"pixel": 500, "value": 800}]},
      "y": {"type": "log", "label": "Intensity", "unit": "a.u.",
            "ticks": [{"pixel": 400, "value": 1}, {"pixel": 100, "value": 1000}]}
    },
    "legend_series": ["sample A", "sample B"]
  }],
  "gap_figures": [{"figure_id": "F2", "reason": "仅图注，无像素"}]
}
```

- 像素坐标：图像左上原点，y 向下。刻度值必须随像素严格单调（增或减均可）。
- 建议 ≥3 个刻度：脚本用共线（linear）/对数共线（log）一致性校验轴型判断。
- 双轴图：为每个 y 轴分别建 figure 条目（如 F1-left / F1-right），注明共用 x 轴与各自系列归属。

## 换算公式（脚本内置，逐点可复算）

- linear：`v = v0 + (p - p0) / (p1 - p0) * (v1 - v0)`
- log：`v = v0 * (v1 / v0) ^ ((p - p0) / (p1 - p0))`
- 误差线：两端像素分别换算，按数值升序输出 `[lo, hi]`。
- 超出两端刻度像素范围的点：`extrapolated: true`，精度声明必须覆盖它。

## points.json

```json
{"points": [{"point_id": "p1", "figure_id": "F1", "series": "sample A",
  "x_pixel": 300, "y_pixel": 250, "read_basis": "marker",
  "y_error_pixels": [280, 220]}]}
```

`read_basis` ∈ curve / marker / error_bar_end / bar_top / box_element。series 必须逐字来自图例；读不出的系列写进结果 `series_gaps` 并给原因。

## 证据分级判据

| 级别 | 判据 | 硬性要求 |
|---|---|---|
| direct_read | 数值/位置可直接从像素或表格单元格读出 | evidence 引用 point_id 或 table_id+row+col 或逐字图注引文+定位 |
| inferred | 由多个可读事实推出的趋势/比较 | 必须写 basis，说明从哪些证据如何推出 |
| undetermined | 图中无法确定（缺口、遮挡、无刻度） | value 必须为 null，不得断言数值 |

## tables.json 与 table_readings

表格单元格逐字转录（字符串），不预转换单位；结果中的 `table_readings` 给出 {table_id, row, col, value, unit}，check 对照单元格数值（容差 1e-9 相对）核验。row/col 为 0 基索引，越界拒绝。
