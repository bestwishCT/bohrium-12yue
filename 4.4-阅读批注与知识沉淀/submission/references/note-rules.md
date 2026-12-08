# 笔记 schema、关联判据与搁置规则

## notes.json 结构

```json
{
  "notes": [
    {"note_id": "N1", "kind": "conclusion", "title": "效率指标",
     "claim": "电池效率达到百分之二十四点五", "annotation_ids": ["A1"],
     "evidence": [{"annotation_id": "A1", "quote": "效率达到 24.5%"}]}
  ],
  "links": [
    {"from_note": "N1", "to_note": "N2", "entity": "钙钛矿",
     "from_quote": "钙钛矿太阳能电池的效率达到 24.5%",
     "to_quote": "氯化甲胺添加剂改善钙钛矿薄膜的结晶质量"}
  ],
  "parked": [
    {"annotation_id": "A5", "reason": "anchor_mismatch：引文实际在第 2 页，待人工校正"}
  ]
}
```

## 笔记五种 kind

| kind | 用途 | 典型来源批注 |
|---|---|---|
| question | 阅读中提出的问题 | 页边批注、问号标记 |
| method | 方法/工艺/步骤要点 | 方法段高亮、划线 |
| conclusion | 原文结论的判断 | 结果段高亮 |
| reusable_point | 可复用到自己工作的要点 | 任意类型 |
| open_doubt | 待验证疑点 | 手写标记、颜色警示 |

- claim 是结构化判断，不是摘抄；但每条 claim 必须由 evidence 中的逐字原文片段支撑（quote 逐字出现在批注原文或评论中）。
- 一条批注可支撑多条笔记；一条笔记可综合多条批注，但 evidence 的 annotation_id 必须都在本笔记 annotation_ids 内。
- 类型与颜色含义随批注保留在 store 中；笔记不得把 handwritten 疑点洗成 conclusion。

## 关联判据（控制过度连接）

1. 实体 ≥2 字符，且不是通用停用词（方法/研究/结果/数据/结论/实验/分析/论文/问题/method/result/data/study/paper/the/and 等）。
2. 实体必须在两端笔记的支撑文本（title+claim+证据引文+来源批注原文与评论）中逐字出现（大小写不敏感）。
3. from_quote/to_quote 分别是两端支撑文本中的逐字依据，且各自包含该实体——他人可按引文复核"为什么连"。
4. 禁止自关联与重复关联；仅共享一个术语而无具体实体的批注不连。

## 重复与版本

- 同哈希副本：extract 自动把批注归并到规范副本，original_file 保留原出处；页坐标因内容一致而不变。
- 版本候选组（词干启发式 V###）：跨版本批注会触发 store 警告。数值/结论冲突时，把新版本批注 parked 并写明"版本关系未裁定"，或人工确认后分别成笔记并在 claim 中注明版本；不得静默合并。

## 搁置（parked）

- 所有 invalid 批注（锚点错位、疑似编造、无权限、坏路径、类型非法、页码越界）必须 parked 并写真实原因。
- valid 但暂无笔记价值的批注也可 parked，但不得同时被笔记引用。
- 搁置不是删除：批注全文、坐标与原因都保留在 store 与结果中，可后续恢复处理。
