# 好任务

生物统计作图最隐蔽的错误是把"同一样本测三次"当成 n=3：技术重复抬高样本数、缩小误差线；配对设计里缺一个条件的个体被悄悄补上均值；对数口径下直接用算术均值冒充几何均值。这些错误图面上看不出来，却直接改变统计结论。本 Skill 面向给定 raw.csv + design.json 的样本汇总、误差线作图与英文图注任务，产出 figure.svg、600 dpi figure.png、caption.txt 与可审计 result.json。明确不处理：显著性检验、自选统计方法、缺失值插补。值得做的原因：n 与误差线口径是审稿必查项，且全部可以编码成确定性检查。

# 好作品

- `SKILL.md`：入口与硬约定（先聚合后统计、n 数个体、配对整体剔除、linear 算术/log10 几何、四者一致）。
- `scripts/make_plot.py`：按题面 CLI `make_plot.py <raw.csv> <design.json> <输出目录>`；列名由 design 指定，聚合（mean/median）、SD(ddof=1)/SEM、log10 全流程在 working scale 完成后回变换显示；SVG 每个数据元素带 data-role/data-value 等审计属性；caption 与 result 同源生成。
- `scripts/miniraster.py`：纯标准库光栅器 + PNG 编码器，输出真实 600 dpi PNG（pHYs 元数据），无第三方依赖。
- `references/design-schema.md`：字段表、不可交换的计算顺序、合成数值示例。

判断规则编码为拒绝：log10 遇 ≤0 值、未知误差线类型、空数据、组内 n=0 都直接失败；n=1 不画误差线并写明；缺失 cell 跳过并警告而不是补造。

# 好效果

本地合成回归 12 组全部通过（`tests/regression.py`）：[1,2,3,4] 的均值 2.5、SD=√(5/3)、SEM=SD/2 逐值断言；log10 下几何均值 31.6228、非对称误差界 10^(1.5±SD) 精确；技术重复 [10,1000] 聚合为 100 而非 505；24 行数据 n=4；配对缺条件个体 I5 整体剔除且图中无其数据点；缺失测量只警告不插补；空 CSV、log10 零值、非法误差线类型被拒绝；解析 SVG 断言散点/均值/误差线数值与 result 一致、caption 的 n 与统计一致；PNG 的 IHDR 尺寸与 pHYs=23622 px/m 实测验证；重复运行字节级一致。

限制：PNG 预览文本使用内置 5×7 ASCII 点阵字体（小写映射大写字形、非 ASCII 字符显示为占位框），SVG 才是可编辑权威图稿；聚合规则仅支持 mean/median；未实现 p 值（题目也不要求）。隐藏案例成绩以平台实际运行为准，本包不含预写答案或虚构基准。
