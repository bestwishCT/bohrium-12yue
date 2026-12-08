---
name: annotation-knowledge-notes
description: Extract reading annotations with page-verbatim anchor verification, preserve highlight/underline/margin/handwritten types and color meanings, merge annotations from duplicate copies, structure notes whose claims point to supporting source fragments, build explainable entity links that reject keyword-coincidence over-linking, and provide deterministic retrieval with source coordinates. Use for 阅读批注、知识沉淀、笔记结构化、知识关联、批注检索、anchor drift、duplicate downloads、version conflicts, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 阅读批注与知识沉淀

## 目标

把散落的阅读批注跑完"抽取→笔记结构化→关联→入库→检索"闭环：每条批注逐字锚定到实际文件的具体页；每条笔记论断指向支撑它的原文片段；每条关联都有两端逐字共享的实体依据；沉淀结果可被真实问题检索到，并可按记录复跑核对。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，确认材料根目录与批注来源（PDF 导出的 JSON 侧车、网页剪藏记录等）；任务的笔记 schema 与 `output_contract` 优先于本 Skill 默认值。
2. **锚点逐字校验**：批注 `quote` 必须在声明文件的声明页（文本按 `\f` 分页）逐字出现。出现在别的页=锚点错位；全文找不到=疑似编造；两者都进 invalid_annotations，只能搁置（parked+原因）或修正后重提，不得直接引用。
3. 类型与颜色不得混并：highlight/underline/margin_note/handwritten 与颜色原样保留；无权限/非 UTF-8 文件如实记录，不假装读过。
4. 重复副本上的批注归并到规范副本（保留 original_file 溯源）；跨版本候选组的批注冲突要显式警告，未裁定前不合并结论。
5. 每条笔记 ≥1 条支撑批注 + ≥1 条逐字证据（引文必须逐字出现在批注原文或评论中）；每条关联的实体必须在两端笔记支撑文本中逐字出现，通用停用词（"方法/研究/the"等）不构成关联。
6. 全量覆盖：每条批注（含 invalid）要么被笔记引用、要么 parked 并写原因，不得静默丢弃。
7. `/app/output/result.json` 含正确 `case_id` 与原 `output_contract` 全部字段；中间文件放 `/app/work`，尽早保存诚实部分结果。

## 执行流程

### 1. 抽取与锚点校验

```bash
python3 /skills/weekly-skill/scripts/notes.py extract --annotations <批注JSON路径> --root <材料根目录> --out /app/work/notes --case /input/case.json
```

脚本仅依赖 Python 3.9+ 标准库。批注 JSON 结构：`{"annotations": [{annotation_id, file, page, type, color, quote, comment}]}`（file 为材料根内相对路径，page 从 1 起）。脚本登记全部材料文件的 sha256、可读性、页数；同哈希副本标 duplicate_of、词干启发式标版本候选组；逐条校验锚点、类型枚举、页码范围；副本批注自动归并。生成 `inventory.json`（valid + invalid_annotations 及真实原因）与空模板。逐条核对后把 `extract_verified` 置 `true`，否则 `build` 拒绝。

### 2. 先保存可恢复的部分结果

按当前契约创建 `/app/output/result.json` 骨架（正确 case_id、部分状态、已处理/待处理清单），随后增量更新。

### 3. 笔记结构化与关联

阅读 [note-rules.md](references/note-rules.md)，编写 `/app/work/notes/notes.json`：

- `notes`：note_id、kind（question/method/conclusion/reusable_point/open_doubt）、title、claim、annotation_ids（≥1，仅限 valid）、evidence（逐字引文，annotation_id 必须在本笔记的 annotation_ids 内）。
- `links`：from_note/to_note、entity（≥2 字符、非停用词、两端逐字出现）、from_quote/to_quote（两端支撑文本中的逐字依据，且包含实体）。
- `parked`：未被笔记引用的批注（含全部 invalid）逐条写真实原因。

### 4. 入库

```bash
python3 /skills/weekly-skill/scripts/notes.py build --inventory /app/work/notes/inventory.json --notes /app/work/notes/notes.json --out /app/work/notes/store.json
```

校验失败（无支撑笔记、转述证据、引用 invalid 批注、漏项、无理由搁置、关键词重合式过度关联、自关联等）整体拒绝。通过后生成 store.json：文档哈希清单、带类型/颜色/页码/文件哈希的批注、带来源坐标的笔记、关联、搁置与跨版本警告。同输入重跑字节级一致。

### 5. 检索验证

```bash
python3 /skills/weekly-skill/scripts/notes.py search --store /app/work/notes/store.json --query "真实问题关键词" --topk 5
```

确定性词元重叠打分，返回笔记与来源坐标（文件、页、类型）。用任务的实际问题验证沉淀条目可被检索到；召回不足时换词重试并在结果说明，不得声称全局召回。`--topk` 必须 >0。

### 6. 映射契约并独立复核

把 store 映射进 `/app/output/result.json`：全量批注清单（含 invalid 与搁置原因）、笔记（kind、claim、逐字证据、来源坐标）、关联及依据、版本/权限警告、状态与不确定性。再运行：

```bash
python3 /skills/weekly-skill/scripts/notes.py check --inventory /app/work/notes/inventory.json --store /app/work/notes/store.json --result /app/output/result.json
```

`check` 重跑全部笔记/关联/覆盖校验，并核对递归 JSON Schema、每条批注与笔记在结果中可追溯、逐条 kind/claim 一致（论断漂移拒绝）、结果保留逐字支撑片段、状态诚实。警告必须人工补核。对照 [runtime-and-output.md](references/runtime-and-output.md) 自查。

## 异常处理

| 情况 | 处理 |
|---|---|
| 批注集合为空 | 合法空 store 与空结果，状态诚实 |
| 锚点错位/疑似编造 | invalid + 真实原因；parked 待人工校正，不得引用 |
| 无权限/无文本层文件 | 登记 error；其上批注 invalid，不假装核对过 |
| 重复副本批注 | 归并到规范副本，original_file 留痕 |
| 跨版本批注冲突 | store 警告 + parked 或人工裁定，不静默合并 |
| 关键词重合的伪关联 | 实体两端逐字校验拒绝；停用词拒绝 |
| 中途预算不足 | 保留已校验部分与未处理 annotation_id，不冒充完整 |

## 适用范围与资源

适用于带页坐标批注侧车的文本材料闭环沉淀；不做 PDF 二进制解析、OCR 或手写识别（上游导出提供 quote 与坐标，本 Skill 负责逐字核验与沉淀），不做文献检索发现与学术写作。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/notes.py`：extract/build/search/check 四个子命令。
- `references/note-rules.md`：笔记 schema、关联判据、搁置与版本规则。
- `references/runtime-and-output.md`：路径、状态与契约核验清单。
- `references/minimal-example.md`：明确标注为合成示意的最小输入、调用与输出，非正式答案。
