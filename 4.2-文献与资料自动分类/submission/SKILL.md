---
name: classify-name-dedup-library
description: Classify research documents into a task taxonomy with verbatim evidence, generate tags with provenance, apply deterministic template naming with NA degradation and collision suffixes, deduplicate by content hash and DOI/title identity, archive preprint/published variants without deletion, and produce a reversible hash-verified batch organization log. Use for 文献分类、自动命名、标签生成、去重、批量整理、duplicate downloads、preprint vs published、missing metadata, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 文献与资料自动分类

## 目标

把一批混杂的文献与资料真正归入目录、打上可核对的标签、改成规范文件名、按内容识别重复与版本，并留下可回滚、可复跑的操作记录。分类不是聊天建议；缺失字段如实标注，不凭空补作者、年份或 DOI；改名与去重不覆盖、不删除。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`。当前任务的 taxonomy、命名模板、文档集合与 `output_contract` 优先于本 Skill 的默认值。
2. 对每份输入文档各写一条决定，不得漏项。分类、标签、命名用字段都必须有逐字证据：`quote` 必须在该文档声明字段中逐字出现（脚本机械校验）。
3. 缺失字段用 `value=null` 降级为 `NA` 命名段，不得编造。确认值必须出现在其证据引文内。
4. 重复按内容哈希；预印本/正式版按 DOI 或 标题+作者+年份 身份组区分。variant 归档到 `_archive/`，不删除、不覆盖；每组恰好一个 canonical。
5. 目标文件名冲突用确定性 `-N` 后缀（按 doc_id 排序），绝不静默覆盖。
6. `/app/output/result.json` 含正确 `case_id` 与原 `output_contract` 全部字段；中间文件放 `/app/work`，尽早保存诚实部分结果。

## 执行流程

### 1. 提取盘点

```bash
python3 /skills/weekly-skill/scripts/classify.py extract --case /input/case.json --out /app/work/classify --root <实际材料目录>
```

脚本仅依赖 Python 3.9+ 标准库。生成 `inventory.json`（doc_id、来源 JSON 路径、标题/一作/年份/DOI/类型、内容 sha256、缺失字段、精确重复组 E###、身份组 I###、原始记录）与 `decisions.template.json`（全量模板，非答案）。文档记录含 `content` 文本时直接哈希；只有 `path` 时按 `--root` 读实际文件哈希，读取失败如实记录。启发式定位错误时用 `--documents-path '$.input.documents'` 显式指定。逐条核对后把 `documents_verified` 置 `true`，否则 `organize` 拒绝。

### 2. 先保存可恢复的部分结果

按当前契约创建 `/app/output/result.json` 骨架（正确 case_id、部分状态、限制说明），随后增量更新。

### 3. 逐条判读

阅读 [classification-rules.md](references/classification-rules.md)，把模板复制为 `/app/work/classify/decisions.json` 并逐条替换：

- `category`：必须在任务 taxonomy 内；`category_evidence` 给出字段与逐字引文。
- `tags`：1–8 个，每个带字段与逐字引文；同义合并，控制粒度（≤40 字符）。
- `name_fields`：first_author/year 的确认值 + 证据；输入缺失则 value=null。
- `duplicate_action`：unique/canonical/variant；组内候选不得留 unreviewed。variant 指向同组 canonical；身份组内不同内容的版本必须写明 `version_kind`（preprint/published/supplement/revision）。
- `rationale` 与 `uncertainty` 如实填写。

### 4. 生成确定性整理计划

```bash
python3 /skills/weekly-skill/scripts/classify.py organize --inventory /app/work/classify/inventory.json --decisions /app/work/classify/decisions.json --out /app/work/classify/plan.json
```

校验失败（漏项、越界类别、编造证据、伪重复、未审组等）整体拒绝。通过后按模板（默认 `{first_author}-{year}-{title_slug}`）计算文件名：NFKC 归一、去非法字符、空格转 `-`、标题 60 字符截断、缺失段 `NA`；variant 归 `_archive/<类别>/`；冲突按 doc_id 顺序加 `-N`。计划含逐条 rollback 映射与计划哈希；同输入重跑字节级一致。

### 5. 执行批量整理

```bash
python3 /skills/weekly-skill/scripts/classify.py apply --plan /app/work/classify/plan.json --root <材料目录> --dest <整理后目录> --out /app/work/classify/log.json
```

逐文件复制并复算哈希：源缺失、源哈希已变（提取后被改动）、目标异内容一律记 failed 且不覆盖；同哈希目标记 already_present（幂等）。失败如实计数，日志 status 为 partial 时结果不得声称 complete。源文件保持原位，rollback 映射支持回退。

### 6. 映射契约并独立复核

把计划与日志映射进 `/app/output/result.json`：全量文档清单（doc_id、类别、目标路径、标签、逐字证据、归属依据、重复/版本处置、缺失字段）、冲突处理、失败与恢复、状态与不确定性。再运行：

```bash
python3 /skills/weekly-skill/scripts/classify.py check --inventory /app/work/classify/inventory.json --plan /app/work/classify/plan.json --result /app/output/result.json --log /app/work/classify/log.json
```

`check` 重验：盘点确认、计划全量覆盖且决定仍合法、目标唯一、日志覆盖与库内副本哈希、递归 JSON Schema、结果逐条与计划一致且含逐字证据（生成文件名不算证据）、状态诚实。警告必须人工补核。对照 [runtime-and-output.md](references/runtime-and-output.md) 逐项自查。

## 异常处理

| 情况 | 处理 |
|---|---|
| 文档集合为空 | 合法空计划与空结果，状态诚实 |
| 作者/年份/DOI 缺失 | metadata_missing 标注，NA 降级命名，不补造 |
| 扫描件/加密件无文本 | 只用实际存在的字段；content_error 如实记录 |
| 同名不同内容 | 不是重复；确定性后缀区分，不覆盖 |
| 同内容不同名 | 精确重复组，variant 归档留痕 |
| 提取后源文件被改 | apply 哈希比对拒绝，记 failed |
| 权限不足/目标冲突 | failed 记录真实原因；结果不得 complete |
| 中途预算不足 | 保留已校验部分与未完成 doc_id，不冒充完整 |

## 适用范围与资源

适用于有限批次的分类、标签、命名、去重与可回滚整理；不做单篇精读、全文翻译、写作润色或文献检索发现。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/classify.py`：extract/organize/apply/check 四个子命令。
- `references/classification-rules.md`：taxonomy 边界、命名模板、去重与版本规则、决定结构。
- `references/runtime-and-output.md`：路径、状态与契约核验清单。
- `references/minimal-example.md`：明确标注为合成示意的最小输入、调用与输出，非正式答案。
