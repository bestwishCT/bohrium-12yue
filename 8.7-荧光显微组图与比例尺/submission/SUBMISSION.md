# 好任务

荧光组图的三个隐性错误会让比较失去依据：通道顺序弄混、同一通道在不同样品用不同亮度范围（逐图自适应拉伸）、比例尺不按实际像素尺寸计算。本 Skill 面向"figure.json + 多页 16 位灰度 TIFF + OME-XML/sidecar 元数据"的多通道组图与比例尺任务，产出 figure.svg（位图面板+可编辑文字）、figure.pdf、300 dpi figure.png 与 figure_info.json。明确不处理：细胞计数/分割/诊断、裁剪视野或非等比拉伸、用生图模型重绘显微结构。值得做的原因：显示范围与比例尺直接决定荧光强弱和结构大小的可比性，且全部可编码为数值硬检查。

# 好作品

- `SKILL.md`：入口与硬约定（同通道跨样品单一显示范围、比例尺严格换算、完整视野与纵横比、元数据矛盾即拒绝）。
- `scripts/make_figure.py`：按题面 CLI `make_figure.py <输入目录> <输出目录>`。内置标准库经典 TIFF 读取（多页 IFD、II/MM、16-bit 无压缩条带）；压缩 TIFF 仅在预装 Pillow 时回退；sidecar JSON 优先、OME-XML 兜底；共享显示范围（配置或跨样品数据 min/max，逐通道记录来源）；伪彩与加法 Merge；SVG/PDF/PNG 三格式输出，PDF 为真实内嵌图像+矢量比例尺+文本。
- `scripts/miniraster.py`：标准库光栅器/PNG 编码（300 dpi pHYs）。
- `references/figure-schema.md`：配置、元数据、换算公式与合成数值示例。

# 好效果

本地合成回归 12 组全部通过（`tests/regression.py`，自写 16-bit 多页 TIFF）：DAPI 跨样品共享 [100,3000]、GFP [50,4000] 并逐通道记录来源；nm→µm 换算（325nm=0.325µm）；比例尺 10µm/0.325µm=30.769px、显示 14.423mm 精确断言；解码 SVG 内嵌 PNG 逐像素验证伪彩 (0,0,167)/(0,0,255) 与 Merge 加法结果，证明共享范围真实生效；面板 30×22.5mm 纵横比精确保留、内嵌位图 64×48 完整视野；figure.png 实测 pHYs=11811（300dpi）；PDF 含 FlateDecode/MediaBox/Helvetica；配置 display_range 覆盖后像素值随之改变（128）；空目录、缺文件、缺元数据、位深矛盾、未知单位、超视野比例尺、退化范围均拒绝；重复运行字节级一致。

限制：TIFF 仅原生支持无压缩 16-bit 灰度（压缩需预装 Pillow，否则诚实报错）；PNG 合成中的文字为点阵近似（SVG/PDF 为真实文本）；假设方形像素（PhysicalSizeX），非方形像素会如实报错而非静默拉伸。隐藏案例成绩以平台实际运行为准，本包不含预写答案或虚构基准。
