# candidates.json 输入结构

```json
{
  "case_id": "C01",
  "candidates": [
    {
      "id": "C01-1",
      "text": "候选表达所在句，逐字来自 Word",
      "location": "第3段第2句（或案例给定锚点）",
      "context": [
        "相邻前句，逐字",
        "相邻后句，逐字",
        "必要时：更远的相关段落句（跨段论证案例）"
      ]
    }
  ]
}
```

## 提取规则

1. ID 与脚本候选清单完全一致（固定案例 C01-…/C02-…/C03-…，公开案例 P01-…）；不得自造或合并 ID。
2. `text` 与 `context` 必须逐字来自原稿；脚本用它们验证判断依据的真实性。
3. 上下文窗口：默认候选所在句 + 前后各 1–2 句；社会学论证类案例需回看命题、伦理边界、方法顺序等更远段落，把相关句一并登记。
4. 候选清单与 Word 高亮数量不一致时，以任务指定清单为准并记录差异。
5. 本文件是盘点，不是判定；判定写入 verdicts.json。

## verdicts.json 结构

```json
{
  "case_id": "C01",
  "judgments": [
    {
      "id": "C01-1",
      "observed_feature": "比较句形式",
      "verdict": "keep",
      "context_function": "承担测量互证，给出比较基准",
      "evidence": [{"location": "第3段第2句", "quote": "逐字引文"}],
      "handling_direction": "保留比较与基准，不删除",
      "preserved_information": []
    }
  ]
}
```

- `verdict` 严格二选一：revise/keep（或 应修改/应保留，脚本归一化）。
- revise 必填 `preserved_information`（不可丢失信息）；keep 的处理方向不得主张删除/削弱。
- 禁止携带 replacement/revised_text 等改写字段。
