# Nanopublication 字段字典与判据

## assertions.json

```json
{"assertions": [{
  "assertion_id": "A001",
  "subject": "Biochar A", "relation": "increases", "object": "adsorption capacity",
  "conditions": "methylene blue system; versus pristine biochar",
  "statement": "Biochar A increases methylene blue adsorption capacity by 25% versus pristine biochar.",
  "evidence": [{"paragraph_id": "PA1", "quote": "Biochar A increases the adsorption capacity of methylene blue by 25%"}],
  "evidence_kind": "direct", "inference_basis": null,
  "confidence": 0.9, "confidence_basis": "explicit quantitative statement in source"
}]}
```

## 粒度判据（脚本编码）

- 单一三元组：一条断言只表达一个关系；并列/因果复合句必须拆分。
- statement：单句（句末标点 ≤1）、≤400 字符、不含 "; " 并列、不得等于任何整段原文。
- 条件限定写 conditions，不丢"在…条件下/与…相比"。
- 重复判定：(subject, relation, object, conditions) 归一化后相同 → 拒绝，应合并。

## 证据判据

- quote 逐字属于所标 paragraph_id；取最小充分片段（能独立支撑断言的最短连续原文）。
- subject 与 object（忽略大小写）必须出现在该断言的证据引文合并文本中——证据必须真的提到双方。
- direct：原文直接陈述；indirect：由原文推出，必须写 inference_basis，置信度相应下调。
- confidence ∈ [0,1]，confidence_basis 必填（说明置信度依据，不是空话）。

## 来源与导出

provenance 六字段：paper_id, doi, title, authors, year, version。缺失 → null 并在结果 metadata_gaps 声明；不得编造 DOI/年份。

nanopubs.json 每条含四层：assertion（三元组+条件+statement）、evidence（片段+段落定位）、provenance、pubinfo（case_id、source_paragraphs）。

nanopubs.trig：每条断言一个 Nanopublication，np:hasAssertion / np:hasProvenance / np:hasPublicationInfo 三个命名图；确定性文本，可被下游按行解析。导出由脚本生成，手改会被 check 拒绝。

## 段落覆盖

每个输入段落 ∈ 被引证据段落 ∪ unused_paragraphs（必须给 reason，如 acknowledgements、无科学结论）。漏项拒绝。
