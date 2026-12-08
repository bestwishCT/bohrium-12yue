# 最小调用示例（合成示意，非正式案例答案）

以下输入、输出均为本地合成示意，仅说明接口与流程；不是任何正式案例的结果。

## 合成输入（case.json 节选）

```json
{
  "case_id": "demo-001",
  "taxonomy": ["太阳能电池", "表征数据"],
  "naming_template": "{first_author}-{year}-{title_slug}",
  "output_contract": {"required": ["case_id", "status", "documents", "uncertainty"]},
  "documents": [
    {"doc_id": "D1", "filename": "paper_final.pdf", "title": "Perovskite solar cells with additive engineering",
     "authors": ["Zhang Wei"], "year": 2024, "doi": "10.1000/demo", "content": "Published version text ..."},
    {"doc_id": "D2", "filename": "paper_preprint.pdf", "title": "Perovskite solar cells with additive engineering",
     "authors": ["Zhang Wei"], "year": 2023, "doi": "10.1000/demo", "content": "Preprint version text ..."},
    {"doc_id": "D3", "filename": "数据.csv", "title": "XRD raw patterns", "content": "xrd,counts\n30,120\n"}
  ]
}
```

## 调用

```bash
python3 scripts/classify.py extract --case case.json --out work
# 核对 inventory 后将 documents_verified 置 true；按模板填写 decisions.json
python3 scripts/classify.py organize --inventory work/inventory.json --decisions decisions.json --out work/plan.json
python3 scripts/classify.py apply --plan work/plan.json --root 材料目录 --dest organized --out work/log.json
python3 scripts/classify.py check --inventory work/inventory.json --plan work/plan.json --result result.json --log work/log.json
```

决定要点：D1 canonical/published；D2 variant/preprint 指向 D1（同 DOI 身份组）；D3 作者年份缺失 → name_fields 均 null。

## 示意输出（节选）

`organize` 计划条目：

```json
{"doc_id": "D1", "action": "move", "target_path": "太阳能电池/Zhang-Wei-2024-Perovskite-solar-cells-with-additive-engineering.pdf"}
{"doc_id": "D2", "action": "archive", "target_path": "_archive/太阳能电池/Zhang-Wei-2023-Perovskite-solar-cells-with-additive-engineering.pdf"}
{"doc_id": "D3", "action": "move", "target_path": "表征数据/NA-NA-XRD-raw-patterns.csv"}
```

`result.json`（示意，字段以实际案例契约为准）：

```json
{
  "case_id": "demo-001",
  "status": "complete",
  "documents": [
    {"doc_id": "D1", "category": "太阳能电池", "target_path": "太阳能电池/Zhang-Wei-2024-Perovskite-solar-cells-with-additive-engineering.pdf",
     "rationale": "正式版期刊论文", "evidence": ["Perovskite solar cells"]}
  ],
  "uncertainty": ["D3 作者与年份缺失，命名降级为 NA"]
}
```

`check` 输出 `{"status": "checked", "errors": [], "warnings": []}` 后方可交付。
