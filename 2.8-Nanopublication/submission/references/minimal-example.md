# 最小调用示例（合成示意，非正式案例答案）

合成段落 PA2："The adsorption capacity of Biochar A reaches 12.5 mg/g at pH 7."

```bash
python3 scripts/nanopub.py init --case case.json --out template.json
python3 scripts/nanopub.py export --case case.json --assertions assertions.json --out work/
python3 scripts/nanopub.py check --case case.json --assertions assertions.json --export work/nanopubs.json --result result.json --trig work/nanopubs.trig
```

示意断言：subject "Biochar A"、relation "reports_value"、object "12.5 mg/g"、conditions "at pH 7"、evidence quote "adsorption capacity of Biochar A reaches 12.5 mg/g at pH 7"（逐字属于 PA2）。

示意导出：nanopubs.json 含 assertion/evidence/provenance/pubinfo 四层；nanopubs.trig 含 `ex:A002 a np:Nanopublication ; np:hasAssertion ...`。

负例示意：引文改成原文没有的 "90%"、relation 写 "proves_everything"、statement 直接照搬整段、或把间接证据的 inference_basis 删掉，export 都会非零退出并指出断言 ID 与原因。
