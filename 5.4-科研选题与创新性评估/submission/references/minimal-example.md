# 最小调用示例（合成示意，非正式案例结果）

以下记录仅演示接口，不代表真实论文、正式测试案例或测评得分。

## 示例输入 `case.json`

```json
{
  "case_id": "synthetic-demo-novelty-001",
  "proposal": "Apply method M2 to a new dataset D2 for task T.",
  "output_contract": {"required": ["case_id", "status", "novelty_claims", "feasibility", "uncertainty"]},
  "sources": [
    {"source_id": "A", "title": "Method M2 for task T", "year": 2024,
     "abstract": "Method M2 improves task T to 92 percent accuracy on dataset D."}
  ]
}
```

## 调用流程

```bash
mkdir -p /app/work/demo /app/output
python3 /skills/weekly-skill/scripts/novelty_assessment.py extract --case /input/case.json --out /app/work/demo
# 核对来源全集后设 sources_verified=true；填写 assessment.json（问题定义/比较/创新点/可行性/冲突/去向）。
python3 /skills/weekly-skill/scripts/novelty_assessment.py assess \
  --inventory /app/work/demo/inventory.json --assessment /app/work/demo/assessment.json \
  --out /app/work/demo/audit.json
# 按契约映射 result.json 后：
python3 /skills/weekly-skill/scripts/novelty_assessment.py check \
  --inventory /app/work/demo/inventory.json --audit /app/work/demo/audit.json \
  --result /app/output/result.json
```

## 示意判定

- 问题定义含可证伪条件："M2 在 D2 上不超过 M 超过 1 个百分点则推翻预期"。
- 比较矩阵：A 的五维（task/method/data/evaluation/conclusion），逐字引文 `Method M2 improves task T to 92 percent accuracy`。
- 创新点 N1（application_transfer）：`novel_within_snapshot`，nearest_work_ids=[A]，boundary 写清快照只用数据集 D、D2 未测；结果内嵌 A 的引文。
- 创新点 N2（method，"把 M2 当新方法"）：`covered`，covered_by 引用 A 的原文。
- 可行性：前提 F1（D 可得，supported，引文 `on dataset D`）+ F2（D2 可在半年内收集，assumed）→ `feasible_with_conditions`，列 conditions 与 risks。

完整字段与判定锚点见 `references/assessment-rubric.md`、`references/runtime-and-output.md` 与脚本 `--help`。
