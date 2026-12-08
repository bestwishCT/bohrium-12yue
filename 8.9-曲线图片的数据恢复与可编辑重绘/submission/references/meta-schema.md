# meta.json 字段与标定（合成约定，正式案例以输入为准）

## 字段

| 字段 | 说明 |
|---|---|
| case_id | 案例标识 |
| plot_box | {x0,y0,x1,y1} 像素坐标（y 向下），须落在图像内且 x0<x1、y0<y1 |
| x_axis | {type:"linear", min, max, name, ticks?} |
| y_axis | {type:"linear"|"log"|"fraction", min?, max?, name, ticks?}；log 要求 min>0；fraction 不需要 min/max |
| series | [{name, color:"#RRGGBB", kind:"line"|"bar"}]，非空 |
| color_tolerance | 可选，每通道绝对容差，默认 40 |

## 标定公式

- x(px) = xmin + (px − x0)/(x1 − x0) × (xmax − xmin)
- y 线性：ymin + (y1 − py)/(y1 − y0) × (ymax − ymin)
- y 对数：10^(log10(ymin) + (y1 − py)/(y1 − y0) × (log10(ymax) − log10(ymin)))
- y fraction：(y1 − py)/(y1 − y0)，即坐标框高度比例 0..1

## 提取规则

- 折线：逐像素列收集颜色匹配像素，取 y 中位数 → 一个 (x,y) 点；输出点数≈框内列数。
- 竖棒：同色连续列段为一根棒；x=段中心对应数值，y=段内最高像素（棒顶）对应数值。
- 颜色不可见系列：0 点 + 警告；全部为空：失败退出，不造数。

## 输出约定

- data.csv 表头固定 `series,x,y`，数值保留 6 位小数。
- figure.svg：轴范围/刻度/轴名/系列颜色/图例与 meta 一致；数据对象为 polyline/rect，文字为 `<text>`；禁止 `<image>`。
- result.json：series_summary（点数、x/y 范围）、warnings、估读性质声明。

## 合成示例（非正式答案）

600×400 图、plot_box=(60,20,560,380)、x∈[0,10]、y∈[0,100] 线性：画 y=10x 红线，恢复值应满足 |y−10x|≤1.5（约 1 像素分辨率 0.28）；中心 x=2/5/8、高 30/60/90 的蓝棒应恢复 x±0.15、y±1.5。
