# 最小调用示例（合成示意，非正式案例答案）

以下输入、输出均为本地合成示意，仅说明接口与流程；不是任何正式案例的结果。

## 输入（case.json 片段）

```json
{
  "case_id": "demo-003",
  "manuscript": [
    {"section_id": "methods", "title": "方法", "text": "本研究为横断面调查。"},
    {"section_id": "discussion", "title": "讨论", "text": "因此，锻炼导致幸福感提升。"}
  ]
}
```

## 调用

```bash
python3 scripts/logic_audit.py extract --case case.json --out work
# 核对 inventory 后把 material_selection_verified 置 true，填写 logic.json
python3 scripts/logic_audit.py audit --inventory work/inventory.json --review work/logic.json --out work/audit.json
python3 scripts/logic_audit.py check --inventory work/inventory.json --audit work/audit.json --result output/result.json
```

`extract` 会抽取主张 K001（author_claim 提示）并标出 `causal_overclaim` lint。

## 示意判定（logic.json 片段）

```json
{
  "claims": [
    {"claim_id": "K001", "kind": "author_claim", "support_level": "unsupported",
     "evidence": [{"section_id": "methods", "quote": "本研究为横断面调查。"}],
     "linked_findings": ["F-C01"], "missing_info": "",
     "rationale": "横断面证据不能支持因果结论。"}
  ],
  "findings": [
    {"finding_id": "F-C01", "facet": "reasoning_chain", "category": "argument_chain",
     "logic_type": "claim_overstrength", "status": "issue", "verdict": "error",
     "severity": "critical", "severity_basis": "因果结论动摇主结论，可改写修正。",
     "location": {"section_id": "discussion", "locator": "discussion#sent1", "quote": "因此，锻炼导致幸福感提升。"},
     "evidence": [{"section_id": "discussion", "quote": "因此，锻炼导致幸福感提升。"},
                   {"section_id": "methods", "quote": "本研究为横断面调查。"}],
     "basis": "横断面设计推出因果结论，相关当因果。",
     "suggestion": "将'锻炼导致幸福感提升'改为'锻炼与幸福感正相关，因果需纵向验证'。"}
  ],
  "lint_dispositions": [
    {"lint_id": "L001", "disposition": "confirmed", "rationale": "观察性设计下的因果结论。", "linked_findings": ["F-C01"]}
  ]
}
```

若该句是"有研究认为锻炼导致幸福感提升[1]"（转述）或"假设锻炼导致幸福感提升"（明示假设），则不得直接报成作者缺陷；需先核对原文或写 `attribution_check`。

## 示意输出（result.json 骨架）

```json
{
  "case_id": "demo-003",
  "status": "complete",
  "claims": ["…主张清单…"],
  "findings": ["…逐条问题…"],
  "facet_coverage": ["…四检查面…"],
  "category_coverage": ["…六类…"],
  "section_review": ["…逐章节通读记录…"],
  "pending": [],
  "uncertainty": []
}
```

实际字段名与结构以当前案例 `output_contract` 为准。
