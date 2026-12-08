---
name: stat-analyze-interpret
description: Run descriptive statistics, assumption-checked group comparisons, effect sizes with confidence intervals, correlation and multiplicity-corrected pairwise tests on research tables, then verify every reported number by recomputation from raw data. Missing values are never zero-filled, duplicates need an explicit key, two-sample tests refuse 3+ groups, and correlation output is bound to causal_claim=false. Use for 统计分析、结果解读、假设检验、效应量、置信区间、描述统计、相关分析、多重比较, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 统计分析与结果解读（可复算门禁）

## 目标与边界

对给定科研表格（CSV/JSON/数据库导出）完成描述统计、推断统计、效应量、置信区间与结果解释，每个数字都能被 `check` 从原始数据重算验证。不做实验设计、样本量估算与论文写作；不把相关当因果；不报告只有 p 值的结论。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，确认字段语义、单位、缺失编码、分组与配对结构、研究设计（观察性/实验性）。口径不明时如实标注并请求确认，不硬算。
2. 缺失值绝不按 0 参与计算；排除数量必须逐组报告。重复记录必须声明真实主键后去除并计数，否则脚本拒绝检验。
3. 每个检验必须带：方法选择依据、假设检验结果、统计量、自由度（如适用）、p 值、效应量（含 CI 或注明无 CI 的原因）、解释与注意事项。
4. 相关分析输出必须 `causal_claim: false`；解释文本不得出现因果断言。
5. `/app/output/result.json` 含正确 `case_id` 与原 `output_contract` 全部字段；中间件放 `/app/work`，尽早保存诚实部分结果。

## 执行流程

### 1. 数据落成工作文件

把案例表格原样存为 `/app/work/data.csv`（或 `.json`）。数据库案例先用平台提供的 sqlite3 工具导出为 CSV 并记录查询语句；字段单位/类型不明时在结果中声明，不猜换算。

### 2. 描述统计与数据问题盘点

```bash
python3 /skills/weekly-skill/scripts/stats.py describe \
  --data /app/work/data.csv --params /app/work/desc-params.json --out /app/work/desc.json
```

`desc-params.json` 例：`{"columns": ["y"], "key": ["sample_id"]}`。输出每列 n_valid/n_missing/n_invalid、均值、样本标准差、中位数、四分位、极值、1.5×IQR 异常标记（只标记不删除）与主键重复组。缺失编码默认含 `""/NA/NULL/NaN/-999/ND`，可用 `missing_tokens` 覆盖。

### 3. 选择并执行检验

按 [methods.md](references/methods.md) 的选择规则写参数文件，然后：

```bash
python3 /skills/weekly-skill/scripts/stats.py test \
  --data /app/work/data.csv --params /app/work/test-params.json --out /app/work/test.json
```

- `test-params.json` 例：`{"value": "y", "group": "group", "method": "auto"}`；配对设计加 `"pairs": "subject_id"`；有重复时加 `"dedupe_key": ["sample_id"]`。
- `auto`：先做 Jarque–Bera 正态性（n<20 视为不可靠→非参数）与 Brown–Forsythe 方差齐性；两组→Welch t 或 Mann–Whitney U；三组以上→ANOVA 或 Kruskal–Wallis；配对→配对 t 或 Wilcoxon 符号秩。
- 硬护栏：两样本方法遇到 3+ 组直接拒绝；组内 n<2、方差为零、配对不足 3 对都如实报错，不输出假数字。
- 相关：`correlate` 子命令，参数 `{"x": "x", "y": "y"}`；成对完整行计算，排除行数报告。
- 多重比较：`pairwise` 子命令输出全部两两比较 + Bonferroni 与 BH 校正 p；不得只挑显著对报告。

### 4. 组装结果并过复算门禁

把各计算输出组装为 `/app/work/results.json`：`{"entries": [{"kind": "test|correlation|describe|pairwise", "params": {...}, "result": {...}}]}`，`result` 必须原样来自脚本输出（门禁按确定性重算逐字段比对，任何改写都会失败）；面向任务的补充解读写在契约要求的其他字段中，不改写 entry。

```bash
python3 /skills/weekly-skill/scripts/stats.py check \
  --data /app/work/data.csv --results /app/work/results.json
```

`check` 从原始数据重算每个 entry 并逐字段比对（数值容差 1e-6 相对误差）：伪造 p 值、把缺失算进 n、单位/口径错报（如均值×1000）、缺效应量、相关声称因果、篡改校正 p 都会被拒绝。修根因，不得绕过。

### 5. 映射到输出契约

把通过门禁的结果映射进 `/app/output/result.json`（正确 `case_id` + 原契约字段），附数据问题清单（缺失/异常/重复计数）、方法选择依据、运行环境（Python 版本、纯标准库、无随机性）与不确定性。解释须区分统计显著与实际意义，标注观察性数据不支持因果结论。参见 [runtime-and-output.md](references/runtime-and-output.md)。

## 异常处理

| 情况 | 处理 |
|---|---|
| 空表/有效样本不足 | 拒绝检验并说明所需最小样本；描述统计输出诚实零计数 |
| 组内方差为零 | 报错不硬算；建议报告描述性差异 |
| 缺失比例过高 | 报告排除计数与比例；结论标注剩余样本代表性风险 |
| 字段单位/口径不明 | 声明缺口，不做猜测换算；必要时列入人工确认 |
| 正态性/方差齐性不成立 | auto 切换非参数并写明依据；显式参数方法给出警告 |
| 数据库导出失败 | 记录真实错误，输出部分结果并声明限制 |

## 适用范围与资源

适用于独立两组/多组比较、配对比较、相关与描述统计；不做回归建模、生存分析、贝叶斯推断与样本量估算。非参数 p 用带结校正的正态/卡方近似（小样本可靠性已在 caveats 声明）；Hedges g 的 CI 用正态近似。

- Python 3.9+ 标准库（含自实现的不完全 Beta/Gamma 函数），无第三方依赖、无网络、确定性。若平台预装 scipy 可用其交叉验证，但本 Skill 不依赖它。
- `scripts/stats.py`：`describe` / `test` / `correlate` / `pairwise` / `check`。
- `references/methods.md`：方法选择规则、假设检验、效应量口径与近似边界。
- `references/runtime-and-output.md`：路径、契约映射与自查清单。
- `references/minimal-example.md`：合成示意最小示例（非正式答案）。