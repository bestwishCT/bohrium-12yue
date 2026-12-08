# 要求.json 与实测方法（合成约定，正式案例以输入为准）

## 字段

| 字段 | 说明 |
|---|---|
| case_id | 案例标识 |
| file_name | 目标文件名，扩展名决定格式：.tiff/.tif/.pdf/.eps |
| width_mm / height_mm | 物理尺寸（必填，>0） |
| dpi | TIFF 必填（>0）；矢量格式不适用 |
| color_mode | rgb / cmyk / grayscale，默认 rgb |
| compression | TIFF：none / deflate / lzw（lzw 需 Pillow），默认 none |
| font_embed | bool；PDF/EPS 是否要求嵌入字体 |
| font_family | 可选，matplotlib 后端字体族 |
| transparency | flatten / preserve，默认 flatten |
| min_line_width_pt | 可选，最小线宽 |
| max_file_size_kb | 可选，文件大小上限 |

## 实测来源（全部读真实文件）

- TIFF：IFD 标签 256/257（像素宽高）、282/283+296（分辨率与单位→dpi）、262（Photometric→色彩）、259（压缩）、338/277（alpha）。物理尺寸 = 像素/dpi×25.4。
- PDF：MediaBox→pt→mm；/BaseFont 与 /FontFile/FontFile2/FontFile3（嵌入）；/SMask、/CA、/ca（透明度）；内容流 `([\d.]+) w`（线宽）；转义文本串搜索。
- EPS：%%HiResBoundingBox（回退 %%BoundingBox）；%%DocumentFonts 与 %%BeginResource: font；setlinewidth；`) show`。
- 图源对照：matplotlib artists（Text/Line2D）或 scene 图元 → 期望文本集合、最小线宽、越界检测。

## 预检项

format、physical_size_mm（±0.5mm）、dpi（TIFF，±1）、compression（TIFF）、color_mode、font_embed（PDF/EPS）、transparency、min_line_width_pt、max_file_size_kb、content_complete（文本齐全且在版面内）。all_pass = 全部 pass。

## 后端与回退

1. matplotlib 主后端：make_figure() → Figure；pdf.fonttype=42 / ps.fonttype=42；TIFF 无 Pillow 时内置编码器（none/deflate）。
2. scene 回退（无 matplotlib）：作图脚本提供 make_scene() → {"items":[{type:line/rect/text, mm 坐标, width/size 为 pt}]}。PDF/EPS 为真实矢量；TIFF 由内置光栅器绘制（文本点阵近似）。base14 字体不嵌入、透明度不保留——相应要求会如实 FAIL。
3. 两者皆不可用：exit 2，不生成文件与预检。

## 合成示例（非正式答案）

85×60mm @300dpi → 1004×709px；PDF MediaBox ≈ 240.945×170.079pt；要求 dpi 300 而文件标签 150 → dpi 检查 measured=150、pass=false。
