# 最小调用示例（合成示意，非正式案例答案）

以下输入、调用与输出全部为本地合成示意，已在提交前用本 Skill 脚本实际运行验证；不冒充任何正式案例结果。示例故意使用"仅摘要"场景，展示强制弃权与范围限制。

## 输入（示意 case.json）

```json
{
  "case_id": "synthetic-example-only",
  "study_type": "randomized_trial",
  "document": {"title": "Abstract-only example", "abstract": "This randomized trial reports that intervention X lowers HbA1c by 0.8% in adults with type 2 diabetes. The primary outcome was HbA1c change at 24 weeks."}
}
```

## 调用

```bash
python3 /skills/weekly-skill/scripts/appraisal.py extract --case /input/case.json --out /app/work/appraisal
# 核对后置 inventory_verified=true；填写 assessment.json（节选）：
```

```json
{
  "study_type": "randomized_trial",
  "dimensions": [
    {"dimension_id": "design_randomization", "judgment": "not_assessable", "evidence": [], "rationale": "fulltext not available", "missing_info": "fulltext section not provided", "confidence": 0.9},
    {"dimension_id": "outcomes_measurement", "judgment": "supported", "evidence": [{"section_id": "S001", "quote": "primary outcome was HbA1c change at 24 weeks"}], "rationale": "outcome defined in abstract", "confidence": 0.8}
  ],
  "bias_domains": [
    {"domain_id": "selection", "state": "insufficient", "evidence": [], "rationale": "abstract does not report conduct details"}
  ],
  "review_flags": []
}
```

（实际 assessment 必须覆盖全部 7 维度与 5 偏倚领域；其余 4 个全文必需维度同样 not_assessable，conclusion_support 用摘要中 "intervention X lowers HbA1c by 0.8%" 判 supported。）

```bash
python3 /skills/weekly-skill/scripts/appraisal.py appraise --inventory /app/work/appraisal/inventory.json --assessment /app/work/appraisal/assessment.json --out /app/work/appraisal/appraisal.json
python3 /skills/weekly-skill/scripts/appraisal.py check --inventory /app/work/appraisal/inventory.json --appraisal /app/work/appraisal/appraisal.json --result /app/output/result.json
```

## 示意输出（appraisal.json 节选，实际运行产生）

```json
{
  "document_mode": "abstract_only",
  "overall": {
    "grade": "low",
    "rule": "all dimensions not_assessable -> insufficient_evidence; else any critical dimension judged concern -> high; else any concern, or any critical dimension not_reported -> moderate; else low",
    "counts": {"concern": 0, "not_assessable": 5, "not_reported": 0, "supported": 2},
    "critical_concerns": []
  }
}
```

注意：`low` 仅表示可判范围内未发现问题；实际输出的 uncertainty 首条即声明 abstract_only 范围限制，5 个弃权维度逐条列出缺失证据。`/app/output/result.json` 须按当前案例 `output_contract` 映射完整评价表与限制。
