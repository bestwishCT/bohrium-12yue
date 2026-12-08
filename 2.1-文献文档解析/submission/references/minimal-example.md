# 最小调用示例（合成示意，非正式案例答案）

以下输入为手工构造的两栏单页示意，仅用于说明接口；不是任何正式案例的提取结果。

输入 `/app/work/lines.json`（节选）：

```json
{
  "case_id": "synthetic-demo",
  "source_file": "demo.pdf",
  "extractor": "pdf-text-tool (demo)",
  "degraded": false,
  "pages": [
    {"page": 1, "width": 600, "height": 800, "lines": [
      {"text": "A Study of Demo Materials", "x0": 60, "y0": 60, "x1": 540, "y1": 74},
      {"text": "1. Introduction", "x0": 60, "y0": 100, "x1": 200, "y1": 112},
      {"text": "Left column first line.", "x0": 60, "y0": 120, "x1": 280, "y1": 132},
      {"text": "Left column second line.", "x0": 60, "y0": 134, "x1": 280, "y1": 146},
      {"text": "Right column first line.", "x0": 320, "y0": 120, "x1": 540, "y1": 132},
      {"text": "Right column second line.", "x0": 320, "y0": 134, "x1": 540, "y1": 146}
    ]}
  ]
}
```

调用：

```bash
python3 scripts/pdfparse.py order --lines lines.json --out blocks.json
python3 scripts/pdfparse.py check --blocks blocks.json --structure structure.json --result result.json
```

示意输出（节选）：标题为通栏块排最前；左栏两行合成一个块，先于右栏块；每块带 `page/column/bbox/kind/text`。structure 将标题块与两个正文块归入 section，check 返回 `{"status": "checked", ...}`。

若把右栏文本伪造进左栏引文、或漏掉一个块，check 会以非零退出并给出具体错误。
