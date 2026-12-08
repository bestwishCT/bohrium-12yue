# 最小调用示例（合成示意，非正式案例答案）

合成两篇论文 D1/D2，各 3 段；字段 removal_efficiency / catalyst_loading / limitation。

```bash
python3 scripts/compare.py init --workorder comparison-workorder.json --out work/
python3 scripts/compare.py check --workorder comparison-workorder.json --matrix matrix.json --synthesis synthesis.json --result result.json
```

示意单元格：`{"field_id": "removal_efficiency", "source_document_id": "D1", "status": "reported", "value": 92, "unit": "%", "paragraph_id": "D1-P02", "quote": "removal efficiency reached 92% after 60 min"}`。

示意 synthesis：G1 组六维全可比（每维带两篇逐字 basis）→ kind quantitative 通过；limitation 两篇均 unreported 保留。

示意输出：`{"status": "checked", "document_count": 2, "field_count": 3, "cell_count": 6, "unreported_count": 2, ...}`。

负例示意：把 D1 的单元格指到 D2-P02、给 unreported 字段编一句"原文未讨论"、或在 units 不可比时仍写 quantitative，check 都会非零退出并给出具体原因。
