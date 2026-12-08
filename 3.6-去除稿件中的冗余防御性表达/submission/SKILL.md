---
name: redundant-defense-removal
description: Revise a finished manuscript to remove redundant defensive expressions - unsupported doubts, strawman-then-deny claims and vague concessions - against the research records and editorial scope, while preserving facts, necessary qualifiers, negative results, reported limitations, locked segments and unauthorized paragraphs byte-for-byte; deliver the full revised text plus a verbatim-traceable change log (DW02 result.json). Use for 去防御性表达、清稿、多余退让清理、必要限定保留, with /input/case.json plus /input/materials/ or environment/cases/C0X/input.json and common contracts in environment/common/.
---

# 去除冗余防御性表达：删多余退让，留必要限定

## 目标

对照研究记录与编辑要求清理成稿中的无据疑虑、先设立再否认的强主张、反复削弱已有发现的空泛退让；保住数据、比较对象、阴性结果、真实限制、作者后续建议与授权范围。交付完整修订稿 + 主要改动说明及材料依据。原稿已合适时可保持原样；修改字数与删除量不代表质量。

## 不可违反的约定

1. 先读运行入口：`/input/case.json` 与 `/input/materials/`（或 `environment/cases/C0X/input.json` 与 `environment/common/` 契约），再读研究记录、完整原稿与编辑要求。授权范围以编辑要求为准。
2. 必要科学限定、阴性结果、忠实翻译与授权外保留文本不是多余设防，不得删除。
3. 只改授权段落；未授权段落与锁定片段逐字保留、顺序不变。
4. 不新增材料外数字与事实；清理退让时不得顺手扩大结论或增强因果。
5. 每处主要改动登记：原文逐字引文、改后逐字引文（纯删除可为空）、记录依据逐字引文（无对应记录时如实写 null 并说明"删除无据表达"）、理由。不得伪造依据。
6. DW02 按输出契约交付 `/app/output/result.json`：`case_id`、`result.text`（完整修订稿）、`evidence`（改动与依据）、`status`、`uncertainties`。中间文件放 `/app/work`，尽早保存诚实部分结果。

## 执行流程

### 1. 建立对照台账

整理 `/app/work/input.json`（结构见 [input-schema.md](references/input-schema.md)）：`records`（研究记录全文）、`original`（完整原稿，段落以空行分隔）、`authorized_paragraphs`（授权段索引，编辑要求未限定时为 null）、`locked_segments`、`protected`（必要限定/阴性结果/真实限制/比较对象/作者建议，逐字来自原稿）、`supported_limitations`（记录支持的限制，record_quote 逐字来自记录）、`redundant_targets`（对照记录确认无据的多余表达，逐字来自原稿）。

### 2. 定位候选

```bash
python3 /skills/weekly-skill/scripts/dehedge_guard.py scan --input /app/work/input.json --out /app/work/findings.json
```

scan 报告退让句及其记录支持状态、先设立再否认候选。backed=true 的退让是必要限定，不清理；候选只是事实定位，是否删除须对照记录确认。

### 3. 最小必要修改

按 [revision-rules.md](references/revision-rules.md) 逐处处理：无据疑虑删除或落到记录支持的具体限制；先设立再否认删掉虚构强主张与空泛否认；空泛退让压缩。每处改动同步登记 changes。原稿已合适的部分保持原样。

### 4. 硬校验

```bash
python3 /skills/weekly-skill/scripts/dehedge_guard.py check --input /app/work/input.json --result /app/output/result.json
```

拒绝：空修订稿；授权外段落被改/删除/乱序；锁定片段被改；必要限定/阴性结果丢失；数字无据新增；新增无据退让；已确认的多余表达仍保留或无改动记录覆盖；改动引文不逐字（伪造原文/改稿/记录依据）；改了稿却无改动留痕。失败就修修订稿或补留痕，不得放宽保护项。

### 5. 交付与自查

对照 [runtime-and-output.md](references/runtime-and-output.md)：修订稿完整可编辑、改动可复核、状态诚实、材料缺口写入 uncertainties。

## 异常处理

| 情况 | 处理 |
|---|---|
| 记录缺失/不可读 | 无法确认无据的表达不删，登记待复核；状态 partial |
| 编辑要求与原稿冲突 | 以编辑要求为准并记录冲突；无法裁定处保留原样 |
| 授权范围不明 | 按最窄范围处理并请求确认，不默认全文可改 |
| 退让有记录支持 | 保留，属必要限定 |
| 预算不足 | 交付已完成改动、未处理清单与限制 |

## 适用范围与资源

适用于成稿的防御性表达清理与复核；不做无记录依据的删除，不预置正式案例答案，不以删除量论质量。

- Python 3.9+ 标准库，无网络。
- `scripts/dehedge_guard.py`：scan / check。
- `references/input-schema.md`：台账结构。
- `references/revision-rules.md`：多余表达分类、最小修改、改动留痕口径。
- `references/runtime-and-output.md`：DW02 契约与自查。
- `references/minimal-example.md`：合成示意（非正式案例答案）。
