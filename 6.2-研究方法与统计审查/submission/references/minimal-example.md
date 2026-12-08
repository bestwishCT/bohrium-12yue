# 最小调用示例（合成示意，非正式案例答案）

以下输入、输出均为本地合成示意，仅说明接口与流程；不是任何正式案例的结果。

## 输入（case.json 片段）

```json
{
  "case_id": "demo-002",
  "manuscript": [
    {"section_id": "results", "title": "结果", "text": "两组评分差异显著（p = 0.32）。"}
  ]
}
```

## 调用

```bash
python3 scripts/methods_stats_audit.py extract --case case.json --out work
# 核对 inventory 后把 material_selection_verified 置 true，填写 review.json
python3 scripts/methods_stats_audit.py audit --inventory work/inventory.json --review work/review.json --out work/audit.json
python3 scripts/methods_stats_audit.py check --inventory work/inventory.json --audit work/audit.json --result output/result.json
```

`extract` 会标出 `p_significance_mismatch`：p = 0.32 ≥ 0.05 却写"差异显著"。

## 示意判定（review.json 中的一条）

```json
{
  "finding_id": "F-S01",
  "facet": "results_reporting",
  "category": "statistical_reporting",
  "defect_nature": "misuse",
  "status": "issue",
  "verdict": "error",
  "severity": "major",
  "location": {"section_id": "results", "locator": "results#sent1", "quote": "两组评分差异显著（p = 0.32）。"},
  "evidence": [{"section_id": "results", "quote": "两组评分差异显著（p = 0.32）。"}],
  "basis": "p = 0.32 大于常用 α = 0.05，与'差异显著'矛盾。",
  "suggestion": "改为'差异无统计学意义（p = 0.32）'，或核对原始输出后更正数值。"
}
```

对应 lint 处置：`{"lint_id": "L001", "disposition": "confirmed", "rationale": "p 值与显著性表述矛盾", "linked_findings": ["F-S01"]}`。若该句实际是转述他人结果或明示假设情形，应 `dismissed` 并写明理由，而不是机械报错。

## 示意输出（result.json 骨架）

```json
{
  "case_id": "demo-002",
  "status": "complete",
  "findings": ["…逐条审查单…"],
  "facet_coverage": ["…五检查面 checked 记录…"],
  "category_coverage": ["…六类 checked 记录…"],
  "pending": [],
  "uncertainty": []
}
```

实际字段名与结构以当前案例 `output_contract` 为准。
