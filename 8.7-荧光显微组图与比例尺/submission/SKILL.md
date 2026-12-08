---
name: fluorescence-montage-scalebar
description: Build multi-channel fluorescence microscopy montages from 16-bit grayscale TIFFs with OME-XML or sidecar JSON metadata - one shared display range per channel across samples, rule-based pseudocolor and additive merge, scale bars strictly from physical pixel size, full field of view and aspect preserved, exporting figure.svg, figure.pdf, 300 dpi figure.png and figure_info.json. Use for 荧光显微组图、比例尺、通道合成、make_figure、S03、16位TIFF、OME元数据.
---

# 荧光显微组图与比例尺（S03）

## 目标

把多样品、多通道 16 位灰度 TIFF 与 Merge 排成可比较的组图：通道对应正确、同一通道跨样品显示范围一致、伪彩与合成按规则、比例尺严格按物理像素尺寸计算，导出文件与 figure_info.json 记录一致。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md`、输入目录 `figure.json`。样品/通道/页序/配色/比例尺/面板宽以配置为准。
2. 同一通道在所有样品间使用同一个显示范围：配置 `display_range` 给出则用配置；否则取该通道跨全部样品的真实数据 min/max。绝不逐图自适应拉伸。
3. 比例尺像素长 = 物理长度 / 物理像素尺寸（统一换算到 µm：nm×1e-3、mm×1e3）；元数据缺失、单位未知、位深/尺寸与 TIFF 矛盾时直接报错，不猜。
4. 保留完整视野与原始纵横比：面板高 = 面板宽 × H/W；不裁剪、不非等比拉伸、严禁用生图模型重绘显微结构。
5. Merge = 各通道伪彩 RGB 逐像素相加并截断到 255；伪彩 = 通道色 × 归一化灰度。
6. 显微图像在 SVG 中保留为位图（base64 PNG），文字为可编辑 `<text>`，比例尺为矢量线；figure_info.json 记录实测像素尺寸、位深、显示范围、比例尺像素/毫米长。

## 运行时调用

```bash
python3 /skills/weekly-skill/scripts/make_figure.py <输入目录> /app/output
```

- Python 3.9+ 标准库：内置经典 TIFF 读取（ uncompressed 16-bit 灰度、多页 IFD、II/MM 字节序）；压缩 TIFF 仅当预装 Pillow 时回退解码，否则如实报错。
- 元数据：优先同名 sidecar JSON（physical_pixel_size/bit_depth/width/height），否则解析 TIFF ImageDescription 中的 OME-XML（PhysicalSizeX/Unit、SizeX/Y、Type）。
- 生成 `figure.svg`、`figure.pdf`（内嵌 FlateDecode 图像 + 矢量比例尺 + Helvetica 文本）、`figure.png`（300 dpi，pHYs=11811 px/m）、`figure_info.json`、`result.json`。

## 执行流程

1. 核对 figure.json（字段见 `references/figure-schema.md`）与每个 TIFF 的元数据来源。
2. 运行脚本；核对 stdout 的 display_ranges 与样品数。
3. 复核 figure_info.json：每通道一个范围、scale_bar_px = length_um/pixel_size_um、panel_height_mm 满足纵横比。
4. 抽查 SVG：image 的 data-sample/data-channel 对应正确；scalebar 的 data-px 与记录一致；通道名/样品名/比例尺文本为可编辑文本。
5. 按案例 output_contract 映射最终 result.json。

## 异常处理

| 情况 | 处理 |
|---|---|
| 缺 figure.json / 样品文件 | 报错退出 |
| 无物理像素尺寸元数据 | 报错退出，不猜比例尺 |
| 位深/宽度与元数据矛盾 | 报错退出 |
| 未知单位 / 非法显示范围 | 报错退出 |
| 比例尺长于视野 | 报错退出 |
| 压缩 TIFF 无 Pillow | 如实报错 |

## 适用范围与资源

样品数、通道顺序、图像尺寸、像素尺寸单位、位深与元数据存放方式按题目范围变化；不做细胞计数、分割或病理诊断。PNG 合成文本为内置点阵字体近似（SVG/PDF 文本为真实字体）。

- `scripts/make_figure.py`：TIFF/元数据读取、共享范围、伪彩/Merge、SVG/PDF/PNG/info 输出。
- `scripts/miniraster.py`：标准库光栅器与 PNG 编码。
- `references/figure-schema.md`：配置字段、换算与合成示例。
- 本地合成回归见 sibling `tests/regression.py`（12 组，含像素级伪彩/Merge 数值断言）。
