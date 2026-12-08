# 最小调用示例（合成示意，非正式案例答案）

以下输入、输出均为手工构造的合成示意，仅说明接口与流程；不对应任何正式测试案例。

## 输入 case.json（节选）

```json
{
  "case_id": "demo-001",
  "task": {"slide_limit": 6, "audience": "组会同行", "minutes": 8},
  "paper": {
    "title": "示例材料循环稳定性研究",
    "sections": [
      {"id": "s1", "heading": "结果", "text": "改性样品循环 300 次后容量保持率为 90.5%。"}
    ],
    "figures": [{"id": "fig1", "kind": "data", "caption": "图1 循环保持率曲线。"}],
    "tables": []
  }
}
```

## 调用

```bash
python3 scripts/paper2ppt.py extract --case case.json --out work
# 依据 inventory 填写 work/outline.json（每页主张+逐字证据+备注）
python3 scripts/paper2ppt.py build --inventory work/inventory.json --outline work/outline.json --out work/deck.pptx
python3 scripts/paper2ppt.py check --pptx work/deck.pptx --inventory work/inventory.json --outline work/outline.json --result result.json
```

## outline.json 中的一页（示意）

```json
{
  "role": "results",
  "title": "300 次循环后保持率 90.5%",
  "bullets": ["改性样品 300 次循环保持率 90.5%"],
  "evidence": [{"source_id": "s1", "locator": "结果段第1句", "quote": "容量保持率为 90.5%"}],
  "figure_refs": [{"id": "fig1", "use": "data"}],
  "notes": "先给结论再展开曲线；被问对照时回指结果段。"
}
```

## 示意输出

- `build`  stdout：`{"status": "built", "slide_count": 6, ...}`
- `check` stdout：`{"status": "checked", "slide_count": 6, "case_id": "demo-001"}`
- 若把 90.5% 写成 91%，build 拒绝：`number 91 not found in cited source text`。

完整可运行样例见 sibling `tests/regression.py`（临时目录生成 pptx 并解包断言，不在提交包内放置二进制）。
