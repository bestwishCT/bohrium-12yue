# 最小调用示例（合成示意，非正式案例答案）

以下为自编合成工程，仅说明接口；PDF 与编译状态在真实环境中以实际编译器为准。

## 工程

```
proj/
  main.tex        % \documentclass{article} + amsmath，含 equation/label/eqref/cite
  sections/results.tex
  refs.bib        % @article{zhang2021, ...}
```

## 调用

```bash
python3 scripts/latexbuild.py lint --project proj --main main.tex --out lint.json
python3 scripts/latexbuild.py plan --report lint.json --out plan.json
python3 scripts/latexbuild.py compile --project proj --main main.tex --out build
python3 scripts/latexbuild.py verify --build build/build.json --result result.json
```

## 示意输出（无编译器环境）

```json
{"compiled": false, "compiler": null, "pdf": null,
 "status": "compiler_unavailable",
 "fallback": "static lint delivered; no PDF was produced and none is claimed",
 "passes": [], "lint_errors": [], "lint_warnings": []}
```

对应 result.json 应写 `status: partial`、`compiled: false` 并列出限制；声称 `compiled: true` 会被 verify 拒绝。
