# 变量表、绑定与单位文法

## variables.json

```json
{
  "variables": [
    {"formula_id": "EQ1", "symbol": "m", "definition_kind": "stated",
     "definition_quote": "mass m in kg", "source_locator": "p.4 第2段",
     "unit": "kg", "notes": ""}
  ],
  "symbol_gaps": [{"formula_id": "EQ2", "symbol": "k", "reason": "原文未定义且上下文不足"}]
}
```

- symbol 用 MathML mi 的原文文本（希腊字母若源 XML 写 `lambda`，symbol 就是 `lambda`）。
- stated：definition_quote 必须逐字存在于 --source-text 文件；source_locator 必填。
- inferred / common_knowledge：notes 必须写依据；不得冒充原文定义。
- 覆盖：每个 parsed 公式的每个符号 ∈ variables ∪ symbol_gaps。

## bindings.json / reported.json（evaluate）

```json
{"m": {"value": 2, "unit": "kg"}, "v": {"value": 3, "unit": "m/s"}}
```
```json
{"value": 9, "unit": "J"}
```

表达式文法：数字、符号、`+ - * / **`、括号、一元负号、`sqrt/exp/log/log10/sin/cos/tan/abs`（单参数）。指数必须是无量纲整数。

## 单位文法

- 复合：`kg*m^2/s^2`、`mg/L`、`J*s`（`**` 与 `^` 等价）。
- 词头：n, u/µ/μ, m, c, d, da, k, M, G。
- 基础表：g, m, s, min, h, mol, K, A, L, Pa, bar, atm, J, eV, W, N, V, Hz, C, 1/dimensionless。
- 温度：degC/°C、degF/°F 仅作为整体单位，仿射换算到 K。
- 量纲向量按 (kg, m, s, mol, K, A) 跟踪；加减要求量纲一致；exp/log/三角要求无量纲。

## verdict 口径

| verdict | 含义 |
|---|---|
| within_tolerance | 报告值换算到 SI 后与复算值相对误差 ≤ 容差 |
| deviation | 量纲一致但超出容差（含数量级错误） |
| unit_mismatch | 量纲不一致 |
| error | 除零、无绑定、非法表达式等，reason 给真实原因 |

相对误差 = |computed_si − reported_si| / max(|computed_si|, |reported_si|)。所有中间值（computed_si、reported_si、量纲、relative_error）写入 evaluation 文件，可独立复算。
