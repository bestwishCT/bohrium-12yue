# scene / profile 字段与规则（合成约定，正式案例以输入为准）

## case.json（输入）

```json
{
  "case_id": "...",
  "reference_style": {
    "palette": {"reactor": "#1f77b4", "pump": "#d62728", "tank": "#2ca02c"},
    "shapes": {"pump": "circle"},
    "font_family": "Arial",
    "font_size": {"title": 14, "label": 10},
    "stroke_width": 1.5,
    "background": "#ffffff"
  },
  "assets": [{"asset_id": "pump-01", "object_type": "pump", "stage": "feed"}]
}
```

## profile.json（冻结的可复用配置）

palette/shapes/font_family/font_size/stroke_width/background/assets 原样规范化；assets 为 asset_id → {object_type, stage}。

## scene.json（每张图）

```json
{
  "figure_id": "fig1", "title": "...", "width_mm": 120, "height_mm": 80,
  "objects": [{"id": "r1", "type": "reactor", "label": "R-101", "x": 60, "y": 40, "w": 16, "h": 10, "asset_id": "reactor-01"}],
  "links": [{"from": "p1", "to": "r1"}],
  "locked": ["r1"]
}
```

坐标单位 mm；x/y 为对象中心。

## 硬规则

- type 必须在 palette；asset_id 必须存在且 object_type 与对象 type 一致。
- 渲染颜色/字体/线宽只来自 profile；check 允许中性色 #000000/#ffffff/none。
- 对象 id 集合与数量必须与 scene 一致；locked 对象及其标签与 baseline 逐字一致。
- 空 scene、重复 id、未知 link 端点：拒绝。

## 合成示例（非正式答案）

reactor=#1f77b4、pump=#d62728（circle）、tank=#2ca02c；pump-01 素材只能用于 pump。把 pump-01 挂到 reactor 上 → "asset misuse" 拒绝；把 fill 改成 #ff00ff → check 报 off-palette。
