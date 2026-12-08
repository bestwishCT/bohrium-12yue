# 分类、命名与去重规则

## decisions.json 结构（逐条）

```json
{
  "doc_id": "D1",
  "category": "太阳能电池",
  "category_evidence": {"field": "title", "quote": "Perovskite solar cells"},
  "tags": [{"tag": "additive engineering", "field": "content", "quote": "additive engineering"}],
  "name_fields": {
    "first_author": {"value": "Zhang Wei", "field": "authors", "quote": "Zhang Wei"},
    "year": {"value": "2024", "field": "year", "quote": "2024"}
  },
  "duplicate_action": "canonical",
  "version_kind": "published",
  "canonical_doc_id": "D1",
  "rationale": "正式版期刊论文，作为规范副本",
  "uncertainty": []
}
```

## 分类与标签

1. 类别必须来自任务 taxonomy；任务未给 taxonomy 时先与任务材料确认词表再分类，不得自造后静默使用。
2. 分类依据优先正文/摘要证据，其次标题、期刊、类型字段；`quote` 必须在声明字段中逐字出现。
3. 跨主题文献选主类别入目录，其余主题用标签表达；每个标签都要有逐字出处。
4. 标签 1–8 个、每个 ≤40 字符；同义合并（如 "XRD" 与 "X-ray diffraction" 取任务词表规范形），避免标签爆炸。

## 命名模板与降级

- 默认 `{first_author}-{year}-{title_slug}`；任务另有模板以任务为准（token 限 first_author/year/title_slug）。
- slug：NFKC 归一 → 去除 `\ / : * ? " < > |` 与控制字符 → 空白转 `-` → 仅保留字母数字 CJK `-_` → 标题段 60 字符截断。
- 缺失字段：`name_fields.*.value=null` → 段为 `NA`。禁止猜测。
- 确认值必须逐字出现在证据引文内，引文必须逐字出现在原字段中。
- 扩展名取自原文件名（小写）。
- 冲突：不同文档映射到同一目标时按 doc_id 排序，第二个起加 `-2`、`-3`；冲突记录进 plan.collisions。

## 去重与版本

| 组 | 判据 | 处置 |
|---|---|---|
| 精确重复组 E### | 内容 sha256 完全一致 | 一个 canonical（move），其余 variant（archive），version_kind 可沿用 canonical |
| 身份组 I### | 归一化 DOI 相同；或 归一化标题+一作+年份 相同 | 区分 preprint/published/supplement/revision；canonical 优先正式版；variant 必须写明 version_kind |
| 无组 | 独立文档 | unique |

- 组内候选不得留 `unreviewed`；不能确认关系时在 rationale/uncertainty 说明并保持独立（unique），不得强行归并。
- variant 一律归档到 `_archive/<类别>/`，保留原内容哈希与指向 canonical 的关系；不删除任何文件。
- 文件名相同但内容不同：不是重复，走冲突后缀规则。
