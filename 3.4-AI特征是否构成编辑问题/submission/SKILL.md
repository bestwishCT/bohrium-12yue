---
name: context-verdict-ai-features
description: Judge each script-flagged candidate expression in a scientific manuscript as strictly revise or keep based on its contextual function, protecting formal definitions, method order, negation scope, evidence limits and conclusion boundaries; deliver per-candidate verdicts with observed features, traceable verbatim evidence and handling direction, without rewriting text or extending beyond the candidate list. Use for AI特征语境判别、候选复核、应修改还是应保留、编辑边界保护, and cases under environment/cases/C0X/input.json with common contracts in environment/common/.
---

# 语境判别：命中形式 ≠ 应该修改

## 目标

对脚本圈出的每个候选表达输出严格二选一判断（应修改 revise / 应保留 keep），说明观察到的表达特征、语境功能、可回查依据与处理方向。保护承担定义、方法顺序、证据限定和结论边界的正常学术表达；不改写原文，不扩大候选范围。

## 不可违反的约定

1. 先读 `environment/resources.yaml`、`environment/common/task-instruction.txt`、`environment/common/output-requirements.md` 与当前案例 `environment/cases/C0X/input.json`，再读实际 Word 原稿与脚本候选清单。
2. 形式命中不自动等于应修改，也不自动等于应保留；每个判断必须回到候选所在句与相邻上下文（必要时回看更远段落）找到语境功能。
3. 输出覆盖全部候选，ID 与输入一致；不新增候选之外的处理对象，不输出全文评语，不输出改写稿。
4. 依据必须是候选文本或其上下文中的逐字引文加位置；不得把规则定义、评分指令或常见 AI 词表冒充原文证据。
5. 判 keep 的候选，处理方向不得主张删除或削弱其关键功能；判 revise 的候选，必须列出不可丢失信息。
6. 输出按统一契约写入 `/app/output/result.json`：`case_id`、`result`（逐候选判断）、`evidence`、`status`、`uncertainties`；中间文件放 `/app/work`。

## 执行流程

### 1. 建立候选盘点

用实际可用的 docx 工具读取 Word，按候选清单与黄色高亮锚点建立 `/app/work/candidates.json`（结构见 [input-schema.md](references/input-schema.md)）：每个候选含 id、逐字文本、位置、上下文句（相邻句；跨段论证案例需登记更远的相关段落）。上下文必须逐字来自原稿。

### 2. 生成判断骨架

```bash
python3 /skills/weekly-skill/scripts/verdict_guard.py template --input /app/work/candidates.json --out /app/work/verdicts.template.json
```

### 3. 逐候选语境判断

复制为 `verdicts.json`，按 [verdict-rubric.md](references/verdict-rubric.md) 逐项填写：

- `observed_feature`：普通语言描述命中的表达形式（比较句、编号结构、强调语、套式连接等）。
- `verdict`：严格 revise/keep。判断依据是语境功能，不是词表。
- `context_function`：该表达在本段承担什么（正式定义/方法顺序/证据限定/结论边界/测量互证/纯连接/程度排序/无据退让/管理处方外推…），不得复述形式特征。
- `evidence`：候选所在句或上下文逐字引文 + 位置。
- `handling_direction`：revise 说明只清理什么、保留什么（`preserved_information` 必填）；keep 说明保护什么功能，不得主张删除/削弱。

### 4. 硬校验与交付

```bash
python3 /skills/weekly-skill/scripts/verdict_guard.py check --input /app/work/candidates.json --verdicts /app/work/verdicts.json
```

拒绝：漏项/重复/越界 ID；非二元判断；空特征/功能/方向；证据不逐字或无位置；keep 却主张删除削弱（严重误伤防线）；revise 缺不可丢失信息；夹带改写稿字段。通过后映射到输出契约交付；无法确定的候选如实写入 uncertainties，不强行二选一之外再加第三态。

## 异常处理

| 情况 | 处理 |
|---|---|
| 候选锚点与 Word 对不上 | 记录真实差异，按文本重建锚点；无法确认的候选标待复核 |
| 上下文不足以判断 | 回看更远段落；仍不足时在 uncertainties 说明缺口，判断仍须二元并给最合理依据 |
| 候选清单与高亮数量冲突 | 以任务指定清单为准，登记差异 |
| 术语/研究设计说明缺失 | 用原稿内证据；不凭领域常识补造定义 |
| 预算不足 | 交付已完成候选、未完成 ID 清单与限制，状态 partial |

## 适用范围与资源

适用于脚本候选的语境复核与编辑边界保护；不做改写（那是保真改写任务），不重跑候选检测脚本，不预置任何正式案例判定。

- Python 3.9+ 标准库；docx 解析依赖运行环境实际工具。
- `scripts/verdict_guard.py`：template / check（只验可定位事实，不凭命中词判语义）。
- `references/input-schema.md`：候选盘点结构。
- `references/verdict-rubric.md`：语境功能分类、判断规则、严重误伤红线。
- `references/minimal-example.md`：合成示意（非正式案例答案）。
