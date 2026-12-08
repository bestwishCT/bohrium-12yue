# 最小调用示例（合成示意，非正式案例答案）

以下均为手工构造的合成示意，仅说明接口与流程。

## 1. 生成/解析模板

```bash
python3 scripts/templatefit.py maketemplate --spec references/example-template.json --out template.pptx
python3 scripts/templatefit.py inspect --template template.pptx --out template-report.json
# stdout: {"status": "inspected", "layout_count": 2, "locked_names": ["Footer", "Logo"], ...}
```

## 2. spec.json（节选，须覆盖起始稿每一页）

```json
{
  "case_id": "demo-001",
  "layout_map": {"title": "Title", "default": "Content"},
  "font_ladder": [2800, 2400, 2000, 1800, 1600, 1400],
  "min_font": 1400,
  "content": [
    {"slide": 1, "title": "示例材料循环稳定性研究", "bullets": [], "notes": ""},
    {"slide": 2, "title": "300 次循环后保持率 90.5%",
     "bullets": ["改性样品保持率 90.5%"],
     "notes": "先给结论再展开曲线；被问对照时回指结果段。",
     "figure": {"media": "fig2.png", "x": 6500000, "y": 1600000, "cx": 5000000, "cy": 3500000}}
  ]
}
```

## 3. 套用与审计

```bash
python3 scripts/templatefit.py fit --deck start.pptx --template template.pptx --spec spec.json --out adapted.pptx --report fit-report.json --sources sources.json
python3 scripts/templatefit.py check --pptx adapted.pptx --template template.pptx --spec spec.json --result result.json --sources sources.json
# check stdout: {"status": "checked", "slide_count": 2, "case_id": "demo-001"}
```

## 示意输出与拒绝行为

- fit-report 每页记录版式、正文实际字号、溢出状态、图表长宽比误差与模板部件 sha256。
- 只覆盖第 1 页而起始稿有 2 页：拒绝 `slides not covered by spec`。
- 把 90.5% 写成 91%：拒绝 `number 91 not grounded in sources`。
- 要求改页脚（locked_overrides）：拒绝；交付件中改主题色：check 拒绝 `template part modified`。

完整可运行样例见 sibling `tests/regression.py`（临时目录生成模板与 deck 并解包断言，不在提交包内放置二进制）。
