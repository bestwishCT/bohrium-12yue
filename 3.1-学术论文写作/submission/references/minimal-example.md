# 最小调用示例（合成示意，非正式案例答案）

以下输入、稿件与输出均为自编合成数据，仅用于说明接口，不代表任何正式案例结果。

## 输入（case.json 片段）

```json
{
  "case_id": "demo-001",
  "materials": [{"id": "M1", "text": "样品A在300 K下比容量为120 mAh/g，循环50次后保持率88%。"}],
  "references": [{"id": "R1", "year": "2021", "title": "Capacity retention of layered cathodes",
                  "text": "Layered cathodes show retention above 80% after 50 cycles at 300 K."}],
  "required_sections": [{"id": "results", "title": "结果"}],
  "locked_texts": []
}
```

## 调用

```bash
python3 scripts/paperwrite.py index --case case.json --out work
# 核对盘点后把 inventory.json 的 material_selection_verified 置 true
python3 scripts/paperwrite.py check --inventory work/inventory.json --manuscript manuscript.json --result result.json
```

## 稿件（manuscript.json 片段，示意）

```json
{
  "case_id": "demo-001",
  "status": "complete",
  "sections": [{
    "id": "results", "title": "结果",
    "text": "样品A在300 K下比容量为120 mAh/g，循环50次后保持率88%。",
    "claims": [{
      "id": "C1",
      "text": "样品A在300 K下比容量为120 mAh/g，循环50次后保持率88%",
      "evidence": [{"source_id": "M1", "quote": "样品A在300 K下比容量为120 mAh/g，循环50次后保持率88%。"}],
      "citations": []
    }]
  }],
  "open_issues": [], "uncertainties": []
}
```

## 示意输出

```json
{"claim_count": 1, "errors": [], "section_count": 1, "status": "checked", "warnings": []}
```
