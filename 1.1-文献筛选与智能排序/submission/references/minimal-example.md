# 最小调用示例（合成示意，非正式案例结果）

以下两条记录仅用于演示输入、命令和输出接口，不代表任何真实论文、正式测试案例或测评得分。

## 示例输入 `case.json`

```json
{
  "case_id": "synthetic-demo-001",
  "research_question": "Does intervention X improve outcome Y in adults with condition Z?",
  "output_contract": {
    "required": ["case_id", "status", "ranked_records", "uncertainty"]
  },
  "k": 1,
  "candidates": [
    {
      "record_id": "A",
      "title": "Intervention X for condition Z: a randomized trial",
      "abstract": "We enrolled adults with condition Z and compared intervention X with placebo. The primary outcome was Y.",
      "year": 2025
    },
    {
      "record_id": "B",
      "title": "Intervention X in pediatric condition Q",
      "abstract": "We studied children with condition Q and measured growth, not outcome Y.",
      "year": 2025
    }
  ]
}
```

## 调用流程

```bash
mkdir -p /app/work/demo /app/output
python3 /skills/weekly-skill/scripts/screening.py extract \
  --case /input/case.json --out /app/work/demo
# 逐条核对原始候选路径、ID和总数后，将inventory.json中的candidate_selection_verified改为true。
# 阅读原文，逐条填写 decisions.json；不要直接提交模板。
python3 /skills/weekly-skill/scripts/screening.py rank \
  --inventory /app/work/demo/inventory.json \
  --decisions /app/work/demo/decisions.json \
  --out /app/work/demo/ranked.json --k 1
# 按本案例 output_contract 映射结果，随后运行：
python3 /skills/weekly-skill/scripts/screening.py check \
  --inventory /app/work/demo/inventory.json \
  --ranked /app/work/demo/ranked.json \
  --result /app/output/result.json
```

## 示意的逐条决定

A：`direct + keep + core_evidence`，对象、问题、方法等维度依据摘要研究设计逐项评分；证据可引用 `We enrolled adults with condition Z`，并在理由中说明人群匹配。  
B：`unrelated + exclude + none`，`exclusion_reason=wrong_population`；证据可引用 `We studied children with condition Q`，说明人群和研究问题均不符合。标题中出现 intervention X 不足以保留 B。

## 示意输出 `result.json`

```json
{
  "case_id": "synthetic-demo-001",
  "status": "complete",
  "ranked_records": [
    {
      "record_id": "A",
      "decision": "keep",
      "relation": "direct",
      "rank": 1,
      "rationale": "The abstract explicitly matches the required adult population and condition.",
      "evidence": [
        {
          "source_path": "$.candidates[0]",
          "field": "abstract",
          "quote": "We enrolled adults with condition Z",
          "supports": "Required adult condition-Z population"
        }
      ]
    },
    {
      "record_id": "B",
      "decision": "exclude",
      "relation": "unrelated",
      "exclusion_reason": "wrong_population",
      "rationale": "The study concerns children with condition Q rather than adults with condition Z.",
      "evidence": [
        {
          "source_path": "$.candidates[1]",
          "field": "abstract",
          "quote": "We studied children with condition Q",
          "supports": "Population and research question mismatch"
        }
      ]
    }
  ],
  "uncertainty": []
}
```
