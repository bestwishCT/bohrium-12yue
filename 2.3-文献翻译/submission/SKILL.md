---
name: glossary-locked-paper-translation
description: Translate research papers into paragraph-aligned bilingual output with an enforced glossary, full paragraph coverage and order, protected numbers/citations/figure-equation references, explicit untranslated marking and a machine check gate. Use for 文献翻译、术语一致性、长文分段翻译、双语对照、译文核验、数字单位引用保真, and tasks providing /input/case.json plus /input/task.md with source text and requiring /app/output/result.json.
---

# 文献翻译：术语锁定 + 段落对齐 + 保真核验

## 目标与边界

把真实文献翻译成段落级双语对照结果：同一术语全篇同一译名、段号与原文一一对应、数字/单位/引用/图表公式编号不被改写，译不准的段落显式标注。只做翻译与核验，不做原文没有的推断。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md` 与实际材料；案例 `output_contract` 优先。原文若为 PDF，先用预装 `pdf-text-tool`（路径以 environment/resources.yaml 为准）提取真实文本；无文字层走渲染+OCR 回退；提取失败的段落标 untranslated，不得凭标签补写原文。
2. 术语表是硬约束：每个 source_term 必须真实出现在原文，锁定唯一 target_term；脚本逐段强制执行，不是写在提示里的建议。
3. 全量覆盖：每个原文段落恰好翻译一次、顺序一致；漏段、重复、错位都会被拒绝。
4. 数字、引用标记 [n]、图表/公式编号（Figure 2/式3 等归一化匹配）必须保留；确需改写数字形式（如拼写为汉字）必须用 number_exemptions 声明真实存在的源 token 与理由。
5. `/app/output/result.json` 含正确 `case_id` 与契约全部字段；每段译文可回指 para_id 与原文定位；中间文件在 `/app/work`；尽早保存诚实部分结果。

## 执行流程

### 1. 整理原文段落（source.json）

按 [translation-rules.md](references/translation-rules.md) 的格式整理 `{case_id, source_language, target_language, output_contract, paragraphs: [{para_id, page, locator, text}]}`。跨页续段合并为一段并记录两侧页码；段落文本逐字来自提取结果。

### 2. 切分与保护token盘点

```bash
python3 /skills/weekly-skill/scripts/transcheck.py segment --source /app/work/source.json --out /app/work
```

产出 segments.json（每段数字/引用/编号清单）与 translation.template.json（全量段落模板）。

### 3. 建术语表（glossary.json）

从原文抽取领域术语（材料、方法、指标、缩写），每条 `{source_term, target_term, rejected_variants?}`。要求：source_term 逐字存在于原文；同一术语全篇唯一译名；缩写与全称分别立条并互相注明。脚本拒绝原文不存在的伪造术语。

### 4. 逐段翻译

携带术语表与上下文逐段填写模板：术语锁定、否定/限定/因果关系忠实、数字单位照抄、引用与编号保留。译不准的段落 `status: "untranslated"` 并在 notes 写明真实原因（乱码、公式图片、语义歧义），不得含混带过。

### 5. 门禁校验

```bash
python3 /skills/weekly-skill/scripts/transcheck.py check --source /app/work/source.json --glossary /app/work/glossary.json --translation /app/work/translation.json --result /app/output/result.json
```

拒绝：漏段/重复/错位、术语不一致或使用被拒变体、数字丢失（豁免必须真实）、引用/编号丢失、原文照抄冒充译文、untranslated 缺原因、存在未译段却标 complete、结果缺段号追溯、契约字段缺失。

### 6. 组装双语结果

`result.json`：pairs（para_id、原文、译文、页码/定位、译法依据 notes）、glossary 全表、untranslated 清单与原因、数字豁免记录、uncertainty、状态。存在未译段时状态只能 partial。契约字段名以案例为准。

## 异常处理

| 情况 | 处理 |
|---|---|
| 文字层缺失/扫描件 | OCR 回退；低置信段落 untranslated + 原因 |
| 公式/表格为图片 | 编号与可见文本保留，内容标 untranslated，不猜 |
| 语言混杂 | 按段落主语言处理，混杂部分 notes 说明 |
| 术语冲突（同词多义） | 分立条目并限定上下文；无法裁定进 uncertainty |
| 数字形式必须改写 | number_exemptions 声明源 token 与理由 |
| 预算不足 | 保留已校验段落与未译清单，状态 partial |

## 资源

- `scripts/transcheck.py`：segment / check，Python 3.9+ 标准库，确定性。
- `references/translation-rules.md`：格式、保护token规则、术语表规范、核验口径。
- `references/minimal-example.md`：合成最小示例（非正式答案）。
