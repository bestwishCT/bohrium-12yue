---
name: source-linked-kb-qa
description: Answer questions over a research knowledge library with verbatim in-library evidence bound to file, chunk coordinates and content hash; declare insufficient_evidence with an explicit missing list when the library has no support; flag conflicting_evidence across files; deduplicate copies and flag version candidates before retrieval. Use for 科研知识库问答、多文件检索、带来源引用、证据回链、不确定性提示、hallucinated citations、duplicate copies、version drift, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 科研知识库问答

## 目标

对知识库内的每个问题给出可回链的回答：每个关键论断绑定具体文件、具体段落坐标与逐字引文；库内没有依据就明说"没有"并列出缺什么；证据互相矛盾时分级提示而不是择一硬答。答案的可信度来自机械校验，不来自流畅措辞。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，确认知识库实际根目录与问题清单；任务的引用格式与 `output_contract` 优先于本 Skill 默认值。
2. **答案必须有库内逐字证据**：每个 answered/conflicting 论断的每条引用都要满足——文件在索引内、可读、非重复副本、当前哈希与索引一致、chunk_id 属于该文件、`quote` 在该 chunk 文本中逐字出现。任何一条不满足即拒绝。
3. **库外不得编造**：不在索引内的文件、转述改写的引文、不存在的段落坐标一律拒绝。insufficient_evidence 不得携带 claims/citations，必须写明 missing（库内缺什么）。
4. 对每个问题各写一条回答，不得漏项；conflicting_evidence 必须引用至少两个不同文件的逐字证据并写 conflict_notes。
5. 引用重复副本时改引规范副本（duplicate_of 指向的文件）；版本候选组只是启发式提示，冲突裁定须人工说明，不得假装已裁定。
6. `/app/output/result.json` 含正确 `case_id` 与原 `output_contract` 全部字段；中间文件放 `/app/work`，尽早保存诚实部分结果。

## 执行流程

### 1. 建立索引

```bash
python3 /skills/weekly-skill/scripts/kbqa.py index --root <知识库根目录> --out /app/work/kbqa --case /input/case.json
```

脚本仅依赖 Python 3.9+ 标准库。对每个 UTF-8 文本文件记录 sha256、可读性与真实错误（无权限、非 UTF-8/无文本层如实记录，不假装读过）；按空行切段，每段生成 `chunk_id = 相对路径#pNNN`、段落序号、行号区间与逐字文本。同哈希文件标记 duplicate_of（规范副本=排序最前路径）；词干启发式标记版本候选组 V###。逐条核对索引与实际目录后把 `index_verified` 置 `true`，否则 `verify` 拒绝。

### 2. 先保存可恢复的部分结果

按当前契约创建 `/app/output/result.json` 骨架（正确 case_id、部分状态、已答/未答清单），随后增量更新。

### 3. 检索与阅读

```bash
python3 /skills/weekly-skill/scripts/kbqa.py retrieve --index /app/work/kbqa/index.json --query "问题关键词" --topk 5
```

确定性词元重叠打分（拉丁词 + CJK 二元组），只检索规范副本，返回 chunk 坐标与逐字文本。`--topk` 必须 >0。检索是召回辅助：命中后必须实际读取 chunk 全文再下论断；召回不足时换查询词重试，仍无依据就按 insufficient 处理，不得用库外知识补答。

### 4. 撰写带证据的回答

阅读 [answer-rules.md](references/answer-rules.md)，编写 `/app/work/kbqa/answers.json`：每个问题一条，`status` 为 answered / insufficient_evidence / conflicting_evidence；answered 的每个 claim 附 citations（file、chunk_id、quote 逐字）；insufficient 写 missing；conflicting 写 conflict_notes 与双方证据。

### 5. 机械校验证据链

```bash
python3 /skills/weekly-skill/scripts/kbqa.py verify --index /app/work/kbqa/index.json --answers /app/work/kbqa/answers.json
```

逐条重验引用文件、哈希（检测索引后库被改动）、chunk 归属、逐字引文、状态语义与全量覆盖。失败就修回答或重建索引，不得绕过校验。

### 6. 映射契约并独立复核

把回答映射进 `/app/output/result.json`：逐问 status、answer、claims+citations（与已验证证据完全一致）、missing、conflict_notes、库范围与版本/权限限制。再运行：

```bash
python3 /skills/weekly-skill/scripts/kbqa.py check --index /app/work/kbqa/index.json --answers /app/work/kbqa/answers.json --result /app/output/result.json
```

`check` 重跑全部证据校验，并核对递归 JSON Schema、问题全覆盖、逐问状态一致、结果内引用与已验证证据逐条一致（篡改/编造引用拒绝）、insufficient 问题不得在结果中造论断。警告必须人工补核。对照 [runtime-and-output.md](references/runtime-and-output.md) 自查。

## 异常处理

| 情况 | 处理 |
|---|---|
| 知识库为空/问题无依据 | insufficient_evidence + missing 清单，合法交付，不编造 |
| 文件不可读/无文本层 | 索引如实记录 error；不得引用该文件支撑论断 |
| 重复副本 | 检索排除副本；引用必须指向规范副本 |
| 版本冲突/证据矛盾 | conflicting_evidence + 双方逐字证据 + conflict_notes，不假装裁定 |
| 索引后库被改动 | verify 哈希比对拒绝；重建索引后重答 |
| 权限受限目录 | walk_errors 记录；结果声明检索范围边界 |
| 中途预算不足 | 保留已验证部分回答与未答 question_id，不冒充完整 |

## 适用范围与资源

适用于有限文本知识库的多文件检索、带引用问答、证据回链与缺证判断；不接入外部检索，不做 PDF 二进制解析（无文本层文件如实标注），不声称全局召回。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/kbqa.py`：index/retrieve/verify/check 四个子命令。
- `references/answer-rules.md`：状态语义、引用格式、缺证与冲突判据。
- `references/runtime-and-output.md`：路径、状态与契约核验清单。
- `references/minimal-example.md`：明确标注为合成示意的最小输入、调用与输出，非正式答案。
