# targets.json 输入结构与提取规则

## 结构

```json
{
  "case_id": "C01",
  "passages": [
    {
      "id": "E01",
      "original": "段落原文，逐字来自 Word",
      "keep_option": true,
      "lock_verbatim": false,
      "protected": {
        "qualifiers": ["待验证", "拟于第二阶段"],
        "citations": ["[12]"],
        "facts": ["种子质量", "零模型"]
      }
    }
  ],
  "document": [
    {"index": 0, "text": "未编号段落原文", "passage_id": null},
    {"index": 1, "text": "E01 段落原文", "passage_id": "E01"}
  ],
  "context": "只读上下文/研究记录文本（可选，仅用于数字有据核对）"
}
```

## 提取规则

1. 编号与黄色高亮共同定位目标段；两者冲突时以逐案任务说明为准并记录不确定性。
2. `original` 与 `document[].text` 必须逐字来自 Word 实际内容（含标点），不得转述。
3. `protected` 每一项必须是 `original` 的逐字连续子串；脚本会拒绝不存在的保护点。
   - qualifiers：研究状态（拟/待验证/计划）、阶段顺序、验收条件、适用范围、例外、否定范围、解释力度词。
   - citations：`[数字]`、`(Author, 年份)` 等引文标记，照抄原形。
   - facts：方向词（增加/降低）、比较基准（零模型/对照）、独有对象与关键结果短语（含阴性结果）。
4. `keep_option` 只给案例明示可原样保留的段（如固定 C01 的 E01）；`lock_verbatim` 给任务要求逐字锁定的段。
5. `document` 覆盖全部段落（含未编号段），顺序与 Word 一致；这是"授权外文本不得动"的结构保证。
6. 数字保护不靠手工列表：脚本自动比对原文与替换稿的数字集合，替换稿新增数字必须能在原文或 context 中找到。

## 核对表口径

- checklist 每项对应一个 declared 保护点，kind ∈ qualifier/citation/fact。
- status 只能在确认替换稿逐字保留后写 preserved；脚本会再次机械验证。
- 不得添加原文不存在的保护点来凑核对表（伪造项会被拒绝）。
