# 最小调用示例（合成示意，非正式案例答案）

合成 MathML：`<formula id="EQ1"><math><mrow><mi>E</mi><mo>=</mo><mfrac><mn>1</mn><mn>2</mn></mfrac><mi>m</mi><msup><mi>v</mi><mn>2</mn></msup></mrow></math></formula>`

```bash
python3 scripts/eqcheck.py parse --xml formulas.xml --out formulas.json --case-id synthetic-eq-001
python3 scripts/eqcheck.py evaluate --expr "0.5*m*v**2" --bindings bindings.json --reported reported.json --tolerance 0.01 --out eval.json
python3 scripts/eqcheck.py check --formulas formulas.json --variables variables.json --evaluations evaluations.json --result result.json --source-text source.txt
```

示意 parse 输出：`{"formula_id": "EQ1", "latex": "E = \\frac{1}{2} m v^{2}", "symbols": ["E", "m", "v"]}`。

绑定 m=2 kg、v=3 m/s，报告 9 J → 示意 evaluate 输出：`{"verdict": "within_tolerance", "computed_si": 9.0, "computed_dimensions": "kg*m^2*s^-2"}`。

负例示意：报告 9 kg → unit_mismatch；报告 90 J → deviation；v=0 时 m/v → error（除零）；变量表写一个公式里不存在的符号 q → check 拒绝。
