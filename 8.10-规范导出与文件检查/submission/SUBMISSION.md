# 好任务

科研图"预览正常、导出翻车"是交付期高频事故：边缘文字被裁、特殊符号缺失、dpi/色彩/压缩/字体嵌入不达标，甚至文件打不开；更糟的是预检报告造假——改个文件头 dpi 标签就宣称高分辨率。本 Skill 面向"技术要求配置 + 平台作图脚本"的规范导出与文件检查：产出按 file_name 命名的 TIFF/PDF/EPS、逐项 required/measured/pass 的 preflight.json 与 result.json。明确不处理：新增科学分析、重设计图稿内容、声称未实测的外部软件兼容性。值得做的原因：交付指标全部可机器实测，而"报告必须来自真实文件"正是可以编码的诚信门槛。

# 好作品

- `SKILL.md`：入口与硬约定（实测来源、达不到就 FAIL、不伪造通过）。
- `scripts/export_artwork.py`：按题面 CLI `export_artwork.py <要求.json> <作图脚本.py> <输出目录>`。主后端 matplotlib（平台作图脚本 make_figure()）；无 matplotlib 时走文档化的 make_scene() 标准库回退（真实矢量 PDF/EPS + 内置光栅 TIFF）；两者皆无则诚实失败。TIFF 读 IFD 标签、PDF 读 MediaBox/字体/透明度/线宽算子、EPS 读 BoundingBox/字体/show，全部实测；文本完整性与越界对照图源检查。
- `scripts/miniraster.py`：标准库光栅器。
- `references/requirements-schema.md`：配置字段、实测方法、后端能力边界。

关键诚信设计：回退后端 base14 字体未嵌入、透明度不保留时，对应要求如实 FAIL 而不是谎报；LZW 无 Pillow 直接报错；篡改文件（dpi 标签 150）实测仍报 150。

# 好效果

本地合成回归 15 组全部通过（`tests/regression.py`；本机无 matplotlib，端到端用文档化 scene 回退后端，matplotlib 主后端由平台环境执行）：TIFF 实测宽高 1004×709、dpi 300、deflate、rgb/cmyk/grayscale 与预检一致；PDF MediaBox 85×60mm、Helvetica、线宽 0.75pt、转义文本实测；EPS HiResBoundingBox 与 show 文本验证；font_embed=true 未嵌入→诚实 FAIL；线宽不足、超大小、preserve 透明度不支持→FAIL；LZW 无 Pillow 拒绝；无可用后端不产出假预检；非法要求拒绝；篡改 dpi 标签文件实测报 150→FAIL；PDF 内容删字→content_complete 报缺失；越界文本→裁切风险 FAIL；重复导出字节级一致。

限制：matplotlib 主后端路径（含 Agg→TIFF、fonttype 42 嵌入）本机无 matplotlib 未端到端跑过，仅回退后端与实测/预检逻辑经过本地验证；回退 TIFF 文本为点阵近似；LZW 依赖 Pillow；不声称任何外部软件兼容性。隐藏案例成绩以平台实际运行为准，本包不含预写答案或虚构基准。
