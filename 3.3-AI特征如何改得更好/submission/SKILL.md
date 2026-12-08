---
name: fidelity-passage-rewrite
description: Rewrite only the numbered, highlighted passages of a scientific Word manuscript so AI-style wording genuinely improves while every fact, number, necessary qualifier, negative result, citation placement and claim strength is preserved; deliver drop-in replacements plus a per-passage fidelity checklist, with executable guards for coverage, locked text, number grounding and citation attribution. Use for 保真改写、AI味清理、指定段落润色、逐段替换稿与保真核对表, and cases under environment/cases/C0X/input.json with common task instructions in environment/common/.
---

# 保真改写：只改圈定段，保住研究含义

## 目标

对编辑已圈定的编号段落（如 E01–E08）交付可直接替换的改写稿与保真核对表：清理套话、重复与拔高，同时保住事实、条件、必要限定、阴性结果、引文落点、证据关系与论断力度。未编号段落一律不动。

## 不可违反的约定

1. 先读 `environment/resources.yaml`、`environment/common/task-instruction.txt`、`environment/common/output-requirements.md` 与当前案例 `environment/cases/C0X/input.json`，再读实际 Word 材料。逐案说明中的编辑目标、锁定要求与保留例外优先。
2. 只处理编号目标段；段内可调整衔接，但不得改未编号段落，不得把改写扩展成全文重写。
3. 必要科学限定（待验证状态、阶段顺序、验收条件、非随机设计、阴性结果、例外、零模型比较、外推边界等）逐字保留；删套话时不得丢失独有事实或引文落点。
4. 不新增材料外事实与数字；不把计划/构造示例/解释写成已完成研究；不增强因果；不移动引文到另一主张。
5. 每段交付替换稿 + 保真核对表；无法保真改善的段落如实标注待复核，不硬改。
6. 输出按统一契约：`case_id`、`result`（逐段替换稿与核对表）、`evidence`、`status`、`uncertainties`，写入 `/app/output/result.json`；中间文件放 `/app/work`。

## 执行流程

### 1. 提取目标与保护点

用运行环境实际可用的 docx 解析工具读取 Word，按黄色高亮与编号定位目标段。按 [input-schema.md](references/input-schema.md) 建立 `/app/work/targets.json`：

- `passages[]`：id、原文逐字、`keep_option`（案例明示可原样保留的段，如 C01 E01）、`lock_verbatim`（逐字锁定段）、`protected`（qualifiers/citations/facts，均须为原文逐字子串）。
- `document[]`：全部段落（含未编号段）按顺序登记，编号段标 `passage_id`。
- `context`：只读上下文材料文本（仅用于数字有据核对）。

保护点从原文与逐案任务说明中提取：研究状态词、方向词、例外、比较基准、引文标记、关键事实短语。脚本会校验每个保护点确实逐字存在于原文。

### 2. 生成核对骨架并逐段改写

```bash
python3 /skills/weekly-skill/scripts/rewrite_guard.py template --input /app/work/targets.json --out /app/work/rewrites.template.json
```

复制为 `rewrites.json` 后按 [rewrite-rules.md](references/rewrite-rules.md) 逐段改写：拆句重排、压缩无效重复、把抽象表态落到具体命题；每段核对 checklist 逐项确认保留。`keep_option` 段可原样保留并写明理由。

### 3. 保真硬校验

```bash
python3 /skills/weekly-skill/scripts/rewrite_guard.py check --input /app/work/targets.json --rewrites /app/work/rewrites.json
```

拒绝：漏段/重复/越界 ID；锁定段被改；必要限定、事实短语、引文丢失；数字丢失或无据新增；引文移出/移入本段；核对表缺项或伪造项；kept_asis 无理由。失败就修改写稿，不得放宽保护点迁就成稿。

### 4. 组装与范围证明

```bash
python3 /skills/weekly-skill/scripts/rewrite_guard.py assemble --input /app/work/targets.json --rewrites /app/work/rewrites.json --out /app/work/full.txt
```

组装只替换编号段，未编号段逐字复制。将逐段替换稿、核对表、组装全文与状态映射到 `/app/output/result.json`（遵循 common 输出契约与原案例字段），尽早保存诚实部分结果。

## 异常处理

| 情况 | 处理 |
|---|---|
| Word 无法解析/高亮丢失 | 记录真实错误；用编号与文本定位重建目标，无法确认的段标待复核 |
| 保护点提取不确定 | 宁可多登记保护点；不确定的写入 uncertainties，不静默删除 |
| 段落无法保真改善 | kept_asis + 理由（如案例允许）或标注待复核，不硬改伤义 |
| 材料冲突 | 列出双方原文位置，按任务优先级处理并留痕 |
| 预算不足 | 交付已完成段、未完成段清单与限制，状态 partial |

## 适用范围与资源

适用于编号圈定段的保真改写与核对；不做全文自由重写，不判断"该不该改"（那是判别任务），不预置任何正式案例答案。

- Python 3.9+ 标准库；docx 解析依赖运行环境实际工具。
- `scripts/rewrite_guard.py`：template / check / assemble。
- `references/input-schema.md`：targets.json 结构与提取规则。
- `references/rewrite-rules.md`：改写手法、保护点分类、核对表口径。
- `references/minimal-example.md`：合成示意（非正式案例答案）。
