---
name: nanopub-assertion-builder
description: Split paper conclusions into atomic verifiable assertions with controlled relation vocabulary, minimal verbatim evidence bound to paragraph ids, direct/indirect evidence classes, complete provenance, duplicate-triple rejection and deterministic JSON+TriG nanopublication export. Use for Nanopublication、断言拆解、证据绑定、来源元数据、结构化导出、断言校验, and tasks providing /input/case.json plus /input/task.md with source paragraphs, requiring /app/output/result.json.
---

# Nanopublication：原子断言 + 最小证据 + 来源链路 + 机器可读导出

## 目标与边界

把论文关键结论拆成一条条可独立判断真假的科研断言，为每条绑定最小充分证据片段与原文位置，输出带完整来源链路的机器可读结构（JSON + TriG）。不把整段摘要塞进一个"断言"字段；不造证据、不造来源。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md` 与实际材料；段落文本逐字来自输入（PDF 材料先用预装 pdf-text-tool/OCR 提取，路径以 environment/resources.yaml 为准）。
2. 每条断言 = 单一 (subject, relation, object) 三元组 + 条件限定；relation 必须来自受控词表；statement 单句、≤400 字符、不得整段照搬。
3. 证据 quote 必须逐字出现在所标 paragraph_id；subject 与 object 必须真实出现在其证据引文中；indirect 证据必须写 inference_basis。
4. 来源元数据（paper_id/doi/title/authors/year/version）缺失字段必须显式声明 metadata_gaps，不得编造；有缺口不得标 complete。
5. 每个输入段落要么支撑某条断言，要么在 unused_paragraphs 中给原因；重复三元组拒绝（应合并）。
6. `/app/output/result.json` 含正确 `case_id` 与契约全部字段；中间文件在 `/app/work`；尽早保存诚实部分结果。

## 受控关系词表

`increases, decreases, correlates_with, causes, part_of, uses, measures, outperforms, associated_with, reports_value`。方向 = subject → object；条件（体系、对照、范围）写入 conditions，不塞进 object。词表外的关系先映射到最近词表项并在 notes 说明，映射不了就不建断言。

## 执行流程

### 1. 生成模板

```bash
python3 /skills/weekly-skill/scripts/nanopub.py init --case /input/case.json --out /app/work/assertions.template.json
```

### 2. 拆解断言（assertions.json）

逐段阅读，把复合结论拆成原子断言：并列拆开、因果与相关分开、数值结论带条件。每条填 `{assertion_id, subject, relation, object, conditions, statement, evidence: [{paragraph_id, quote}], evidence_kind, inference_basis, confidence, confidence_basis}`。证据取**最小充分片段**，不是整段。格式与判据见 [schema.md](references/schema.md)。

### 3. 校验并导出

```bash
python3 /skills/weekly-skill/scripts/nanopub.py export --case /input/case.json --assertions /app/work/assertions.json --out /app/work
```

export 先做全部硬校验（伪造引文、主体缺证据、词表外关系、整段照搬、复合句、重复三元组、indirect 无依据、置信度越界），通过后写 nanopubs.json（assertion/evidence/provenance/pubinfo 四层）与 nanopubs.trig（np:hasAssertion/hasProvenance/hasPublicationInfo 三图）。

### 4. 门禁与结果

```bash
python3 /skills/weekly-skill/scripts/nanopub.py check --case /input/case.json --assertions /app/work/assertions.json --export /app/work/nanopubs.json --result /app/output/result.json --trig /app/work/nanopubs.trig
```

拒绝：导出与已校验断言/来源不一致（手改导出）、trig 缺断言、metadata 缺口未声明、有缺口标 complete、段落既无断言也无 unused 声明、契约缺字段。result.json 组装：assertion_ids、断言总数、证据类型分布、metadata_gaps、unused_paragraphs、uncertainty、状态。

## 异常处理

| 情况 | 处理 |
|---|---|
| 断言找不到支撑片段 | 不建断言；段落进 unused_paragraphs 并说明 |
| 证据跨图表 | 图注/表头文本可作证据并标定位；纯像素内容不猜 |
| 断言与证据冲突 | 删除或降级为 indirect + 依据；冲突写入 uncertainty |
| 来源元数据缺失 | metadata_gaps 声明，状态 partial |
| 扫描无文本层 | OCR 回退；低置信段落不产断言 |
| 空段落集 | 合法空导出 + 诚实状态 |

## 资源

- `scripts/nanopub.py`：init / export / check，Python 3.9+ 标准库，确定性。
- `references/schema.md`：字段字典、粒度判据、证据最小充分性、TriG 形态。
- `references/minimal-example.md`：合成最小示例（非正式答案）。
