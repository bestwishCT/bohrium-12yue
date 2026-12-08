# 好任务

统计数字本身不难算，难的是数字之外：缺失被当 0、重复不去、三组数据塞进两样本 t 检验、正态性与方差齐性从不检验、报告只有 p 值没有效应量与置信区间、多重比较不校正、相关被写成因果。这些误用让结论无法进入真实科研流程。本作品聚焦一个可检查的问题：**让每个统计结论都带方法选择依据、假设检验、效应量与区间，并让任何第三方能从原始数据机械重算、逐字段验证报告数字**。

# 好作品

交付可由 Agent 加载的 `stat-analyze-interpret` Skill：

- `SKILL.md`：从读取 `/input/case.json`、`task.md` 到产出 `/app/output/result.json`（保留原 `output_contract` 与 `case_id`）的完整流程。
- `scripts/stats.py`：Python 3.9+ 纯标准库（自实现不完全 Beta/Gamma 函数，t/F/χ² p 值精确或带声明的近似），五个子命令：`describe`（n/缺失/异常标记/重复组）、`test`（auto 按 JB 正态性 + Brown–Forsythe 方差齐性选 Welch/Mann–Whitney/ANOVA/Kruskal–Wallis/配对 t/Wilcoxon）、`correlate`（Pearson+Spearman，强制 `causal_claim=false`）、`pairwise`（全对 + Bonferroni/BH）、`check`（从原始数据确定性重算每个 entry，逐字段比对）。
- `references/`：方法选择规则与近似边界表、运行路径与自查清单、实际运行过的合成最小示例。

硬护栏编码在脚本里：缺失绝不按 0 计入且逐组报告排除数；整行重复未声明主键即拒绝检验；两样本方法遇 3+ 组拒绝；组内 n<2/零方差/配对不足如实报错；p-only 报告（缺效应量）拒绝；相关声称因果（标志或文本）拒绝；篡改 p 值、n、均值口径（×1000）拒绝。适用于独立/配对组比较、相关与描述统计；不做回归、生存分析与样本量估算，近似边界全部书面声明。

# 好效果

本提交不含正式案例答案或虚构基准分数；正式三案例（UCI Concrete/Iris/Wine 快照与 SQLite 库）与基础 Agent 对照由平台统一运行。

本地合成回归 15 组全部通过（`tests/regression.py`，python3 直接运行）：特殊函数对照教科书临界值（χ²/F/t）、auto 方法选择（正态→Welch、小样本偏态→Mann–Whitney）、缺失排除计数、伪造 p 拒绝、缺失计入 n 拒绝、p-only 拒绝、三组误用两样本拒绝、多重比较全对报告与篡改校正 p 拒绝、重复主键护栏、相关当因果双重拒绝、单位口径错报拒绝、配对设计与未配对排除、空数据诚实处置、重复运行字节一致。这些验证的是工具可靠性门槛，不冒充正式效果对照；实际增益以平台三案例三次重复的真实运行记录为准。

维护约定：方法或脚本变更须同步更新 methods.md 并重跑全部回归；不得放宽门禁或预写答案。