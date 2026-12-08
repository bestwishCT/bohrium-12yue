# 最小调用示例（合成示意，非正式案例答案）

以下输入、输出均为本地合成示意，仅说明接口与流程；不是任何正式案例的结果。

## 输入（case.json 片段）

```json
{
  "case_id": "demo-001",
  "manuscript": [
    {"section_id": "results", "title": "结果", "text": "合金样品的硬度提高了 20%[1]。"}
  ],
  "references": [
    {"ref_id": "1", "entry": "Wang L et al. 2022", "source_text": "Hardness increased by 20% after aging treatment."}
  ]
}
```

## 调用

```bash
python3 scripts/citation_audit.py extract --case case.json --out work
# 核对 inventory 后把 material_selection_verified 置 true，填写 adjudications.json
python3 scripts/citation_audit.py audit --inventory work/inventory.json --adjudications work/adjudications.json --out work/audit.json
python3 scripts/citation_audit.py check --inventory work/inventory.json --audit work/audit.json --result output/result.json
```

## 示意判定（adjudications.json 中的一条）

```json
{
  "finding_id": "F-C001",
  "category": "citation_support",
  "citation_id": "C001",
  "status": "pass",
  "verdict": "none",
  "severity": "info",
  "location": {"section_id": "results", "locator": "results#sent1", "quote": "合金样品的硬度提高了 20%[1]。"},
  "citation_support": {
    "ref_key": "1",
    "support_level": "fully_supported",
    "source_quote": "Hardness increased by 20% after aging treatment.",
    "missing_info": ""
  }
}
```

若参考文献未提供 `source_text`，同一条判定必须改为 `support_level: cannot_determine`、`status: needs_recheck`，并在 `missing_info` 写明需要 Wang L et al. 2022 的原文；不得断言引用不支持。

## 示意输出（result.json 骨架）

```json
{
  "case_id": "demo-001",
  "status": "complete",
  "findings": ["…逐条判定，含位置/原文/严重度/建议…"],
  "coverage": ["…六类 checked 记录…"],
  "pending": [],
  "uncertainty": []
}
```

实际字段名与结构以当前案例 `output_contract` 为准。
