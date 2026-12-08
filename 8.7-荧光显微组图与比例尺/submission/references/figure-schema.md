# figure.json 与元数据约定（合成约定，正式案例以输入为准）

## figure.json

| 字段 | 说明 |
|---|---|
| case_id | 案例标识 |
| samples | [{name, file}]，file 为输入目录内 TIFF 文件名 |
| channels | [{name, color:"#RRGGBB", page}]，page 为 TIFF 页索引（缺省按序） |
| merge | bool，默认 true，追加 Merge 列 |
| display_range | 可选 {通道名: [lo, hi]}；缺省通道用跨样品数据 min/max |
| scale_bar | {length, unit: um/nm/mm} |
| panel_width_mm | 面板显示宽，默认 30；高按图像纵横比自动 |

## 元数据（二选一）

- sidecar JSON（与 TIFF 同名 .json）：`{"physical_pixel_size":{"value":0.325,"unit":"um"},"bit_depth":16,"width":64,"height":48}`
- OME-XML（TIFF ImageDescription）：`<OME ...><Image><Pixels SizeX SizeY Type="uint16" PhysicalSizeX PhysicalSizeXUnit .../></Image></OME>`

单位换算统一到 µm：nm×1e-3、mm×1e3；未知单位拒绝。位深/宽度声明与 TIFF 实际矛盾即拒绝。

## 计算规则

- 显示归一化：v8 = clip((v − lo)/(hi − lo)) × 255（四舍五入）；同通道所有样品共用 [lo,hi]。
- 伪彩：RGB = 通道色 × v8/255（整除）；Merge = 逐像素相加截断 255。
- 比例尺：bar_px = length_um / pixel_size_um；显示长 bar_mm = bar_px × panel_width_mm / W；bar_px > W 拒绝。
- 面板：宽 panel_width_mm，高 = 宽 × H/W（纵横比精确）；完整视野，不裁剪。

## 输出

- figure.svg：image（base64 PNG，data-sample/data-channel）+ text（通道/样品/比例尺标签）+ line（data-role=scalebar，data-px）。
- figure.pdf：每面板独立 FlateDecode 图像 XObject + 矢量比例尺 + Helvetica 文本。
- figure.png：300 dpi 合成（pHYs=11811 px/m）。
- figure_info.json：layout、channels、display_ranges 与来源、scale_bar、samples[]（width/height/bit_depth/pixel_size_um/metadata_source/panel_height_mm/scale_bar_px/scale_bar_mm）。

## 合成数值示例（非正式答案）

pixel=0.325 µm、bar=10 µm → bar_px=30.769；W=64、面板宽 30mm → bar_mm=14.423、面板高 22.5mm（H=48）。DAPI 跨样品 [100,3000]：值 2000 → v8=167 → 蓝 (0,0,167)；值 3000 → 255。Merge 在 DAPI 亮点且 GFP 背景处 = (0,0,167)。
