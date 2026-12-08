---
name: export-artwork-preflight
description: Export a scientific figure to TIFF/PDF/EPS per a technical requirement config via the provided make_figure() plotting script (matplotlib backend) or a documented stdlib scene fallback, then preflight the ACTUAL file - physical size, dpi, color mode, compression, font embedding, transparency, line width, file size and content completeness - writing required/measured/pass per check plus all_pass. Use for 规范导出、文件检查、preflight、export_artwork、S06、TIFF、PDF、EPS.
---

# 规范导出与文件检查（S06）

## 目标

按技术要求配置导出科研图稿（TIFF/PDF/EPS），并对真实生成文件逐项实测预检。preflight.json 的每个 measured 必须来自对实际文件的读取；绝不声称未做过的软件兼容测试，绝不把改 dpi 标签或插值放大谎称原生高分辨率。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md`、要求.json：file_name、尺寸、dpi、色彩模式、压缩、字体嵌入、透明度、最小线宽、文件大小上限以配置为准。
2. 作图脚本由平台提供（make_figure() 返回 matplotlib Figure）。matplotlib 可用时为主后端；TIFF 无 Pillow 时用内置编码器从 Agg 缓冲写出；LZW 压缩需要 Pillow，缺失时诚实报错。
3. 无 matplotlib 的环境：仅当作图脚本另提供 make_scene()（mm 坐标 line/rect/text 图元，见 references/requirements-schema.md）时走标准库回退后端，导出真实矢量 PDF/EPS 与栅格 TIFF；两者皆无则诚实失败，不伪造文件或预检通过。
4. 回退后端限制如实反映在预检：base14 字体未嵌入（font_embed=true 会 FAIL）、EPS/回退 PDF 不支持保留透明度（preserve 会 FAIL）。不得为通过检查而谎报。
5. 预检逐项 required/measured/pass + all_pass；任何一项不达标如实 FAIL，文件仍交付供核查。

## 运行时调用

```bash
python3 /skills/weekly-skill/scripts/export_artwork.py <要求.json> <作图脚本.py> /app/output
```

- 生成 `/app/output/<file_name>`、`preflight.json`、`result.json`。
- 实测方式：TIFF 读 IFD 标签（宽高、XResolution+ResolutionUnit、PhotometricInterpretation、Compression、ExtraSamples）；PDF 读 MediaBox、/BaseFont 与 /FontFile*、/SMask 与 /CA|ca、内容流 `w` 线宽算子；EPS 读 %%HiResBoundingBox、%%DocumentFonts、setlinewidth、`) show` 文本。
- 线宽与文本完整性同时对照图源（matplotlib artists 或 scene 图元）：文本缺失、越界（边缘裁切风险）都会使 content_complete FAIL。

## 执行流程

1. 校验要求.json（非法格式/缺 dpi/未知色彩模式等直接拒绝）。
2. 运行脚本；读 stdout 的 backend 与 failed 检查列表。
3. 逐项核对 preflight.json：measured 与文件实际属性一致；all_pass 为各 pass 的逻辑与。
4. 若有 FAIL：定位根因（配置、作图脚本或后端能力），修复后重跑；不得手改 preflight 数值。
5. 按案例 output_contract 映射最终 result.json，如实附带 backend 与限制。

## 异常处理

| 情况 | 处理 |
|---|---|
| 非法要求（格式/dpi/色彩/压缩/透明度） | 报错退出 |
| 无 matplotlib 且无 make_scene | 诚实失败，不产出假预检 |
| LZW 无 Pillow | 报错，建议 none/deflate |
| 字体嵌入/透明度达不到 | 对应检查 FAIL，如实交付 |
| 文件超大小/线宽不足/文字缺失越界 | 对应检查 FAIL |

## 适用范围与资源

从已有作图脚本进入，不新增科学分析；不声称未在外部软件实际验证的兼容性。回退栅格化文本为点阵近似（TIFF 预览），矢量 PDF/EPS 文本为真实字体。

- `scripts/export_artwork.py`：双后端导出 + 文件实测 + 预检。
- `scripts/miniraster.py`：标准库光栅器。
- `references/requirements-schema.md`：配置字段、实测方法与回退约定。
- 本地合成回归见 sibling `tests/regression.py`（15 组，含篡改文件实测、假通过拒绝）。
