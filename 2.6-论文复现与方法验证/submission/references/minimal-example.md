# 最小调用示例（合成示意，非正式案例答案）

合成方法脚本 `methods/m1.py`：`print(json.dumps({"metrics": {"rmse": 0.121}}))`；论文声明 RMSE 0.12（Table 2），事前容差 relative 0.05。

```bash
python3 scripts/repro.py plan --case case.json --case-dir case/ --out plan.json
python3 scripts/repro.py run --plan plan.json --case-dir case/ --out run.json
python3 scripts/repro.py compare --plan plan.json --run run.json --out comparison.json --case-dir case/
python3 scripts/repro.py check --plan plan.json --run run.json --comparison comparison.json --result result.json --attribution attribution.json
```

示意 compare 输出条目：`{"method_id": "M1", "metric": "rmse", "claimed": 0.12, "observed": 0.121, "deviation": 0.00833, "status": "within_tolerance"}`。

负例示意：运行后把容差改成 10.0 再 compare → "plan changed after run" 拒绝；脚本退出码 1 → execution_failed 且必须归因；声明引文在 source_text 中找不到 → plan 拒绝。
