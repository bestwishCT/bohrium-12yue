# 回答状态、引用格式与缺证判据

## answers.json 结构（逐问）

```json
{
  "question_id": "Q1",
  "status": "answered",
  "answer": "器件 A 的光电转换效率为 24.5%。",
  "claims": [
    {"claim": "光电转换效率为 24.5%",
     "citations": [{"file": "notes/device-a.md", "chunk_id": "notes/device-a.md#p001", "quote": "光电转换效率为 24.5%"}]}
  ],
  "missing": [],
  "conflict_notes": ""
}
```

## 三种状态的判据

| 状态 | 何时使用 | 硬性要求 |
|---|---|---|
| answered | 库内有直接支撑每个关键论断的逐字证据 | ≥1 claim；每 claim ≥1 引用；引用五重校验（文件在索引、可读、非副本、哈希一致、quote 逐字在 chunk 内） |
| insufficient_evidence | 检索与换词重试后库内仍无依据 | claims 必须为空；missing 非空，写明缺什么（哪类文档/哪个对象/哪个字段）；answer 说明"没有"而不是猜测 |
| conflicting_evidence | 库内证据互相矛盾且无法用版本关系裁定 | 引用来自 ≥2 个不同文件的逐字证据；conflict_notes 写明矛盾点与裁定所需信息 |

## 引用粒度与回链

- 引用坐标 = 文件相对路径 + chunk_id（段落序号）+ 行号区间（索引提供）+ 文件 sha256（索引提供）。他人可按坐标回到原文逐字核对。
- `quote` 必须是 chunk 文本的连续逐字子串；不得省略号拼接、不得转述、不得翻译后冒充原文。
- 一个论断跨多段时给多条引用，每段各自逐字。
- 重复副本不作为引用来源；引规范副本（duplicate_of 目标）。
- 版本候选组（V###）内的文件都可引用，但若两版本数值矛盾，按 conflicting_evidence 处理并在 conflict_notes 说明版本关系未裁定。

## 缺证与不确定性分级

1. **无依据**：insufficient_evidence + missing（缺对象/缺字段/缺文档类型）。
2. **证据矛盾**：conflicting_evidence + 双方引用 + conflict_notes。
3. **证据部分可读**：不可读文件记录在索引 error；回答只基于可读部分，并在结果 uncertainty 声明范围限制。
4. **检索范围边界**：结果声明实际检索的目录范围、排除的重复副本与不可读文件；不声称全局召回。

## 禁止事项

- 用模型常识或库外知识补答后伪装成库内证据。
- 为凑 answered 而引用不相关 chunk（quote 逐字但语义不支撑论断——人工复核项）。
- 把检索命中列表直接当答案；命中必须读原文再论断。
- 修改索引或原文件来迁就回答；库变了就重建索引重答。
