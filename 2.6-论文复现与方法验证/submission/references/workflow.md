# 复现验算格式与口径

## case.json

```json
{
  "case_id": "来自输入",
  "output_contract": {"required": ["...案例原样..."]},
  "source_text": "逐字论文/工单文本，指标引文必须能在其中找到",
  "methods": [
    {"method_id": "M1", "entry": "methods/m1.py", "args": [],
     "claimed_metrics": [{"metric": "rmse", "value": 0.12, "source_locator": "Table 2", "quote": "RMSE 0.12"}],
     "tolerance": {"kind": "relative", "value": 0.05}}
  ],
  "materials": [{"item": "original repository", "status": "missing"},
                {"item": "trial data", "status": "provided", "locator": "case bundle"}]
}
```

- entry 相对 --case-dir 解析；plan 记录文件 sha256。
- tolerance 事前声明：absolute（|observed−claimed| ≤ value）或 relative（|observed−claimed|/max(|claimed|,1e-12) ≤ value）；value ≥ 0。
- quote 必须逐字存在于 source_text；无出处的指标声明拒绝。

## 方法脚本执行契约

- 命令：`python3 <entry> <args...>`，cwd = case-dir，超时默认 120s。
- 成功：退出码 0，且 stdout 中某一行是含 `"metrics"` 对象的 JSON（取最后一个合法行）。
- 失败/超时/无 metrics：如实记录，不补造。

## 防篡改链

plan_hash = sha256(plan 去掉 plan_hash 后的规范化 JSON)。run.json 与 comparison.json 都携带 plan_hash；compare 重算并核对，同时（给 --case-dir 时）重算方法文件哈希。运行后改容差、改声明、改脚本 → 拒绝，必须重新 plan+run。

## 分类与归因

| status | 判据 | 归因 cause_kind |
|---|---|---|
| within_tolerance | 偏差 ≤ 事前容差 | 不需要 |
| deviation | 量值超出容差 | environment / data / implementation / underspecified |
| metric_missing | 脚本成功但未报告该指标 | 同上（说明缺什么） |
| execution_failed | 非零退出/超时/无输出/文件被改 | execution_failure 或具体原因 |

归因条目：`{method_id, metric, cause_kind, explanation, evidence}`；explanation 必须具体，不接受"结果不同"。

## 结论分级

- 全部 within_tolerance 且材料齐全 → 可复现（complete）。
- 存在 deviation/missing/failed 或缺失材料 → 部分复现（partial），列明限制。
- 无法运行任何方法 → 不可复现/insufficient_evidence，说明原因。
- 本流程是合成试验验算，不声称原作者代码复现或物理实验复现。
