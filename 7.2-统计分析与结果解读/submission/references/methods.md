# 方法选择规则与口径

## 选择流程（auto 的实际逻辑）

1. 解析分组：缺失组标签排除并计数；组内缺失/不可解析值排除并逐组计数，绝不按 0 计入。
2. 重复护栏：存在整行重复且未声明 `dedupe_key` → 拒绝检验（防止样本量凭空变大）。声明主键后按规范化键去重保留首条并计数。
3. 假设检验：
   - 正态性：逐组 Jarque–Bera（偏度/峰度，χ²(2) 近似）。**n<20 时判为 `not_reliable_small_sample`，auto 按非正态处理**；n<3 或零方差给出对应 verdict。
   - 方差齐性：Brown–Forsythe（对组中位数绝对偏差做 ANOVA F 检验），比 Levene 均值版更稳健。
4. 方法：
   - 2 组独立：两组均 `normal_not_rejected` → Welch t（不假设等方差）；否则 Mann–Whitney U。
   - ≥3 组：全部正态且方差齐 → 单因素 ANOVA；否则 Kruskal–Wallis。
   - 配对（声明 `pairs` 键）：差值正态 → 配对 t；否则 Wilcoxon 符号秩。未配成对排除并计数。
   - 两样本方法遇 3+ 组、或配对方法缺键：硬拒绝。

## 统计量与近似边界（必须向读者声明）

| 方法 | p 值计算 | 效应量 | 已知近似 |
|---|---|---|---|
| Welch t | 精确 t 分布（不完全 Beta），Welch–Satterthwaite df | Hedges g（含小样本校正 J） | g 的 CI 用正态近似 SE |
| Mann–Whitney U | 正态近似 + 结校正 + 连续性校正 | rank-biserial r = 2U₁/(n₁n₂) − 1 | 小样本（每组 <8）可靠性低，caveats 声明 |
| ANOVA | 精确 F 分布 | η² = SS_between/SS_total | η² 无 CI（未实现非中心 F） |
| Kruskal–Wallis | χ²(k−1) 近似 + 结校正 | (H−k+1)/(N−k) | 小样本近似 |
| 配对 t | 精确 t 分布，df=n_pairs−1 | Cohen d_z = mean(d)/SD(d) | 无 CI |
| Wilcoxon 符号秩 | 正态近似 + 连续性校正 | matched-pairs rank-biserial | 小样本近似 |
| Pearson/Spearman | t 近似，df=n−2 | r / ρ 本身 | Spearman 的 t 近似在 n<20 可靠性低 |

方向约定：Welch/配对差值 = 组1 − 组2（组名按字典序）；g、r 为正表示组1更高。均值差 CI 用精确 t 临界值（二分法求逆）。

## 多重比较

`pairwise` 输出全部 C(k,2) 对：原始 p、Bonferroni p（×m 截断到 1）、BH 校正 p（步进式）。禁止只报告显著对；禁止换方法凑显著。家族定义以任务声明的比较集合为准。

## 解释规范

- p<0.05 只说明「在 α=0.05 下统计显著」，不等于效应重要、不等于假设成立、不等于因果。
- 必须同时给出效应量与（可得的）CI，并对照领域背景判断实际意义。
- 观察性数据的相关/组间差异一律不支持因果断言；`causal_claim` 恒为 false。
- 置信区间是对总体参数的区间估计，不是个体取值范围。
- 假设不成立、样本不足、口径不明时写明剩余不确定性与需人工确认的环节。