# 翻译输入格式与核验规则

## source.json

```json
{
  "case_id": "来自输入", "source_language": "en", "target_language": "zh",
  "output_contract": {"required": ["...案例原样..."]},
  "paragraphs": [
    {"para_id": "P001", "page": 1, "locator": "Abstract", "text": "逐字原文段落"}
  ]
}
```

- para_id 全篇唯一、按原文顺序；跨页续段合并并在 locator 记录两侧页码。
- 段落文本必须逐字来自实际提取/OCR，不得改写、补全或翻译后再当原文。

## 保护 token（脚本自动盘点并核验）

| 类别 | 识别 | 核验 |
|---|---|---|
| 数字 | `\d+(?:[.,]\d+)?%?`（含单位中的指数数字） | 源段数字多重集 ⊆ 译文数字多重集；改写需 number_exemptions |
| 引用 | `[12]`、`[5, 6]` 等 | 多重集完全一致 |
| 图表/公式编号 | Figure 2 / Fig. 2 / Eq. 3 / Table 1 / 图2 / 式3 / 表1 | 归一化为 kind:number 后多重集一致（中英互认） |

number_exemptions 每条 `{source_token, reason}`：source_token 必须真实存在于该段源文本；只豁免声明的出现次数。小数逗号（3,5 → 3.5）等格式差异也走豁免，留下审计记录。

## glossary.json

```json
[{"source_term": "graphene oxide", "target_term": "氧化石墨烯",
  "rejected_variants": ["石墨烯氧化物"]}]
```

- source_term 必须逐字（拉丁词按词边界、忽略大小写；CJK 按子串）出现在至少一个原文段落。
- 同一 source_term 唯一；rejected_variants 列出已知错误译法，出现即拒绝。
- 缩写与全称分别立条；术语表随译文一起交付，可复用维护。

## translation.json

```json
[{"para_id": "P001", "source_text": "...", "target_text": "...",
  "status": "translated", "number_exemptions": [], "notes": "译法依据"}]
```

- status ∈ translated / untranslated；untranslated 必须 notes 写真实原因。
- 译文不得与原文逐字相同（不同语言对时视为未翻译）。
- 段落顺序必须与 source 一致；每段恰好一次。

## 状态规则

- 全部 translated 且核验通过 → complete。
- 存在 untranslated → 只能 partial（或 insufficient_evidence/failed），并列出受影响段落与人工接管点。
- result.json 必须能追溯到每个 para_id（pairs 或等价结构），含 uncertainty/limitations。
