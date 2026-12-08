# 最小调用示例（合成示意，非正式案例结果）

以下记录仅演示接口，不代表真实论文、正式测试案例或测评得分。

## 示例输入 `case.json`

```json
{
  "case_id": "synthetic-demo-trend-001",
  "research_question": "How did catalyst research evolve in this snapshot?",
  "output_contract": {"required": ["case_id", "status", "stats", "claims", "uncertainty"]},
  "sources": [
    {"source_id": "A", "title": "Alloy catalysts", "year": 2019,
     "abstract": "We report alloy catalysts for CO2 reduction."},
    {"source_id": "B", "title": "Single-atom catalysts", "year": 2022,
     "abstract": "Single-atom catalysts achieve high atomic efficiency."}
  ]
}
```

## 调用流程

```bash
mkdir -p /app/work/demo /app/output
python3 /skills/weekly-skill/scripts/trend_analysis.py extract --case /input/case.json --out /app/work/demo
# 核对来源全集后设 sources_verified=true；填写 analysis.json（主题/归属/阶段/代表作/论断）。
python3 /skills/weekly-skill/scripts/trend_analysis.py analyze \
  --inventory /app/work/demo/inventory.json --analysis /app/work/demo/analysis.json \
  --out /app/work/demo/audit.json --window 3
# 按契约映射 result.json 后：
python3 /skills/weekly-skill/scripts/trend_analysis.py check \
  --inventory /app/work/demo/inventory.json --audit /app/work/demo/audit.json \
  --result /app/output/result.json
```

## 示意要点

- 主题 T1=alloy catalysts、T2=single-atom catalysts；A 归 T1、B 归 T2，各附逐字引文。
- 阶段 P1(2019–2021)、P2(2022–2022) 覆盖观测年份；代表作 A(method_first)、B(milestone)。
- trend 论断引用 `yearly.2019=1`、`yearly.2022=1`；evolution 论断用 A、B 两条跨年份证据说明从合金到单原子的转移。
- 无年份来源会进入 `undated_source_ids`，不进入年度统计。

完整字段与判据见 `references/trend-method.md`、`references/runtime-and-output.md` 与脚本 `--help`。
