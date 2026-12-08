# 最小调用示例（合成示意，非正式案例结果）

以下两条记录仅演示输入、命令与输出接口，不代表任何真实论文、正式测试案例或测评得分。

## 示例输入 `case.json`

```json
{
  "case_id": "synthetic-demo-dr-001",
  "research_question": "Does intervention X improve outcome Y in adults with condition Z?",
  "output_contract": {"required": ["case_id", "status", "conclusions", "uncertainty"]},
  "sources": [
    {"source_id": "A", "title": "Trial of X in Z",
     "abstract": "In adults with condition Z, intervention X improved outcome Y at 12 weeks.", "year": 2024},
    {"source_id": "B", "title": "Review of Z",
     "abstract": "Long-term effects of intervention X remain uncharacterized.", "year": 2023}
  ]
}
```

## 调用流程

```bash
mkdir -p /app/work/demo /app/output
python3 /skills/weekly-skill/scripts/deep_research.py extract \
  --case /input/case.json --out /app/work/demo
# 逐条核对来源路径、ID 和总数后，把 inventory.json 的 sources_verified 改为 true。
# 阅读材料，填写 analysis.json（拆解/检索/留痕/证据/结论/冲突/空白/去向），不要提交模板。
python3 /skills/weekly-skill/scripts/deep_research.py assemble \
  --inventory /app/work/demo/inventory.json \
  --analysis /app/work/demo/analysis.json \
  --out /app/work/demo/audit.json
# 按本案例 output_contract 映射结果后运行：
python3 /skills/weekly-skill/scripts/deep_research.py check \
  --inventory /app/work/demo/inventory.json \
  --audit /app/work/demo/audit.json \
  --result /app/output/result.json
```

## 示意分析要点

- 子问题 Q1（12 周疗效）、Q2（长期 durability，依赖 Q1）。
- 检索步 P1 executed（工具调用 T1 返回 A）；P2 executed（T2 返回空）→ 只能作限定范围 search_gap。
- 证据 E1 引用 A 的 `abstract` 逐字片段 `intervention X improved outcome Y at 12 weeks`。
- 结论 C1（fact，回链 E1）；C2（undetermined，回链 B 的 `Long-term effects of intervention X remain uncharacterized`）。

## 示意输出 `result.json`（节选）

```json
{
  "case_id": "synthetic-demo-dr-001",
  "status": "complete",
  "conclusions": [
    {"conclusion_id": "C1", "subquestion_ids": ["Q1"], "kind": "fact",
     "text": "The snapshot trial reports improvement at 12 weeks.",
     "evidence_refs": ["E1"],
     "evidence_quotes": ["intervention X improved outcome Y at 12 weeks"],
     "confidence": 0.8, "uncertainty": ""}
  ],
  "gaps": [
    {"gap_id": "G1", "type": "search_gap", "search_step_ids": ["P2"],
     "text": "No long-term study returned by the recorded snapshot search.",
     "scope_note": "limited to snapshot search P2"}
  ],
  "uncertainty": ["finite snapshot; no global recall claimed"]
}
```

完整字段与校验规则见 `references/runtime-and-output.md` 与脚本 `--help`。
