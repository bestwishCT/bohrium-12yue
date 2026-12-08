---
name: digitize-curve-image
description: Recover visually readable line/bar data from a PNG or JPG chart using meta.json calibration (linear x; linear, log or fraction-of-box-height y), separate series by color, export data.csv (series,x,y) and a truly editable vector figure.svg without embedding the bitmap, and report honest per-series recovery status. Use for 曲线图片数据恢复、可编辑重绘、digitize、S05、坐标标定、对数轴 and tasks providing an image plus meta.json.
---

# 曲线图片的数据恢复与可编辑重绘（S05）

## 目标

从只剩位图的折线/竖棒图中估读可辨认的数据，重绘为文字可编辑、数据对象为真实矢量的 SVG。恢复结果是图片估读，不是找回原始测量记录；原图位图严禁嵌入 SVG 冒充矢量。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md`、`meta.json`：plot_box 像素坐标、x 轴（线性）、y 轴（linear/log/fraction）、系列名称/颜色/类型全部以 meta 为准。
2. 标定公式：x = xmin + (px−x0)/(x1−x0)·(xmax−xmin)；y 线性同构；log 在 log10 空间线性插值；fraction 直接输出 (y1−py)/(y1−y0)。log 轴 min≤0、未知轴类型、plot_box 越界一律拒绝。
3. 系列按颜色分离（容差可配，默认每通道 ±40）；折线逐列取匹配像素 y 中位数，竖棒按连续列段取顶边。颜色不可见的系列报告 0 点并警告，绝不造数；全部系列为空则诚实失败。
4. 输出 `data.csv` 表头固定 `series,x,y`；`figure.svg` 只含真实矢量图元（polyline/rect/line）与可编辑 `<text>`，不得出现 `<image>`。
5. result.json 如实记录估读性质、各系列点数与范围、警告；满足案例 output_contract。

## 运行时调用

```bash
python3 /skills/weekly-skill/scripts/digitize.py <图片> <meta.json> /app/output
```

- PNG：内置标准库解码器（8-bit 灰度/RGB/调色板/含 alpha，非隔行）。
- JPG：仅当环境预装 Pillow 时解码；未安装则如实报错，不静默伪造。隔行 PNG、16-bit PNG 同样如实报错。
- 生成 `data.csv`、`figure.svg`、`result.json`；确定性、无网络。

## 执行流程

1. 核对 meta.json（字段见 `references/meta-schema.md`）；确认 plot_box 与图像实际坐标框一致（可先读图检查边框像素位置）。
2. 运行脚本，读 stdout 的每系列点数与 warnings。
3. 抽查 data.csv：端点/极值/台阶位置应与原图目视一致；竖棒 x 为棒中心、y 为棒顶数值。
4. 检查 figure.svg：轴范围、刻度、轴名、系列颜色与图例必须与 meta 一致；确认无 `<image>` 元素。
5. 若某系列 0 点：核对颜色容差或确认该系列确实不可见；不得用"合理猜测"补数据。
6. 按案例 output_contract 映射最终 result.json，保留估读性质声明。

## 异常处理

| 情况 | 处理 |
|---|---|
| 空白图/颜色全不匹配 | 报错退出，不生成数据 |
| 单系列不可见 | 0 点 + 警告，其余系列照常 |
| log min≤0 / 未知轴类型 | 报错退出 |
| plot_box 越界或反向 | 报错退出 |
| JPG 无 Pillow / 隔行 PNG | 如实报错，说明限制 |

## 适用范围与资源

限题目声明的二维折线图与竖棒图；不做自然照片、插画、工程图纸矢量化；不声称恢复丢失的原始测量。曲线交叠、抗锯齿混色、虚线会被估读为中位位置，存在像素级误差（约 1 像素对应的数值分辨率），须在结果中如实说明。

- `scripts/digitize.py`：解码、标定、系列分离、CSV/SVG/result 输出。
- `references/meta-schema.md`：meta 字段、标定公式与合成示例。
- 本地合成回归见 sibling `tests/regression.py`（9 组，含已知真值数值断言）。
