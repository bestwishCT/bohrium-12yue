# 最小调用示例（合成示意，非正式案例答案）

合成线性图：x 轴 nm（像素 100→400，500→800），y 轴 a.u.（像素 400→0，100→100，y 向下）。

```bash
python3 scripts/figread.py calibrate --calibration cal.json --out lock.json
python3 scripts/figread.py convert --calibration lock.json --points points.json --out data.json
python3 scripts/figread.py check --calibration lock.json --data data.json --tables tables.json --result result.json
```

输入点 `{"point_id": "p1", "figure_id": "F1", "series": "sample A", "x_pixel": 300, "y_pixel": 250, "read_basis": "marker", "y_error_pixels": [280, 220]}`。

示意输出（节选）：`{"x": 600.0, "y": 50.0, "x_unit": "nm", "y_unit": "a.u.", "y_error": [40.0, 60.0], "extrapolated": false}`，另生成 data.csv。

负例示意：把 series 改成图例中不存在的名字、或给只有图注的 F2 造点，convert 立即非零退出并指出原因。
