# 最小调用示例（合成示意，非正式案例结果）

以下记录仅演示接口，不代表真实论文、正式测试案例或测评得分。

## 示例输入 `case.json`

```json
{
  "case_id": "synthetic-demo-sr-001",
  "research_question": "Does intervention X improve outcome Y in adults with condition Z?",
  "output_contract": {"required": ["case_id", "status", "flow", "claims", "uncertainty"]},
  "sources": [
    {"source_id": "A", "title": "RCT of X in Z",
     "abstract": "Randomized trial in adults with condition Z: intervention X improved outcome Y at 12 weeks.", "year": 2024},
    {"source_id": "B", "title": "X in pediatric Q",
     "abstract": "We studied children with condition Q and measured growth.", "year": 2023}
  ]
}
```

## 调用流程

```bash
mkdir -p /app/work/demo /app/output
python3 /skills/weekly-skill/scripts/systematic_review.py extract --case /input/case.json --out /app/work/demo
# 核对来源全集后设 sources_verified=true；先写 protocol.json（见 review-protocol.md）。
python3 /skills/weekly-skill/scripts/systematic_review.py screen \
  --inventory /app/work/demo/inventory.json --protocol /app/work/demo/protocol.json \
  --screening /app/work/demo/screening.json --out /app/work/demo/screening-audit.json
python3 /skills/weekly-skill/scripts/systematic_review.py quality \
  --inventory /app/work/demo/inventory.json --protocol /app/work/demo/protocol.json \
  --screening /app/work/demo/screening-audit.json --quality /app/work/demo/quality.json \
  --out /app/work/demo/quality-audit.json
python3 /skills/weekly-skill/scripts/systematic_review.py synthesize \
  --inventory /app/work/demo/inventory.json --screening /app/work/demo/screening-audit.json \
  --quality /app/work/demo/quality-audit.json --synthesis /app/work/demo/synthesis.json \
  --out /app/work/demo/review-audit.json
# 按契约映射 result.json 后：
python3 /skills/weekly-skill/scripts/systematic_review.py check \
  --inventory /app/work/demo/inventory.json --screening /app/work/demo/screening-audit.json \
  --quality /app/work/demo/quality-audit.json --review /app/work/demo/review-audit.json \
  --result /app/output/result.json
```

## 示意判定

- A：round1 include → round2 include（条款 I1，fulltext_available=true，引文 `intervention X improved outcome Y at 12 weeks`）；质量评价后进入纳入集。
- B：round1 exclude（条款 E1 人群不符，引文 `children with condition Q`）→ round2 not_applicable。
- flow：identified=2, round1_excluded=1, round2_excluded=0, pending=0, included=1。
- finding 论断只引用 A 的逐字原文；scope_statement 声明快照边界。

完整字段与校验规则见 `references/review-protocol.md`、`references/runtime-and-output.md` 与脚本 `--help`。
