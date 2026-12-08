---
name: screen-rank-literature
description: Screen and rank candidate literature against a research question with auditable evidence, direct/indirect/unrelated labels, keep/pending/exclude decisions, duplicate-version handling, deterministic top-k ordering and explicit uncertainty. Use for 文献筛选、智能排序、candidate paper triage、systematic-search result prioritization、search09、duplicate exports、conflicting screening opinions, and tasks that provide /input/case.json plus /input/task.md and require /app/output/result.json.
---

# 文献筛选与智能排序

## 目标

对当前有限候选快照逐条完成有证据的筛选、分层和排序。优先保证标准一致、关键文献靠前、全部输入可追溯；不处理底层数据库接入，不把任务扩展成全文综述或无依据的实时检索。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际关联材料。当前任务的研究问题、纳排标准、原始字段、标签词汇、`k` 和 `output_contract` 优先于本 Skill 的通用默认值。
2. 对所有原始候选各写一次决定。不得只输出前几条，不得因去重、信息不足或运行中途中断而静默漏项。
3. 只引用真实输入中的连续原文。不得补造文献、摘要、查询结果、人工复核、执行记录或基准分数。
4. `/app/output/result.json` 必须含正确 `case_id` 和原 `output_contract` 的全部字段，保持其字段名、类型、枚举和嵌套结构。本 Skill 的通用结构不得覆盖个案契约。
5. 将中间文件放在 `/app/work`，最终结果放在 `/app/output`。尽早保存诚实的部分结果，再增量完善。

## 执行流程

### 1. 明确问题和输出

读取并记录：研究问题、对象/人群、干预或方法、目标证据、研究设计、时间与其他范围、排除条件、给定查询、`k`、提交标签和输出契约。区分实际执行过的查询与仅由输入提供的查询。

查看 `/app/work` 和 `/app/output` 后创建所需目录，并运行：

```bash
python3 /skills/weekly-skill/scripts/screening.py extract --case /input/case.json --out /app/work/screening
```

该脚本仅依赖 Python 3.9+ 标准库。它生成：

- `/app/work/screening/inventory.json`：原始候选、定位、ID、元数据缺口和重复候选组。
- `/app/work/screening/decisions.template.json`：全量决定模板，不是可提交答案。

立即逐条核对 `candidate_source_path` 和 `candidate_count` 是否就是任务指定候选全集。自动提取只生成待确认盘点，`candidate_selection_verified` 初始为 `false`，不能直接排序。已知的准确路径可在提取时显式传入，例如 `--candidate-path '$.input.candidates'`。

若启发式定位错误，停止使用该盘点，按原始输入建立同结构且包含全部 `original` 记录的 `inventory.json`，再生成等价决定表；不得修改原输入来迁就脚本。只有在原始路径、每条 ID 和总条数都已与输入逐条对齐后，才将 `candidate_selection_verified` 改为 `true`。`rank` 和 `check` 会拒绝未确认盘点。

### 2. 先保存可恢复的部分结果

按当前案例 `output_contract` 创建 `/app/output/result.json` 骨架，写入正确 `case_id`、契约允许的部分完成状态、已有字段、空/部分主结果及“尚待逐条判断”的限制。后续每次形成有效中间成果都更新，避免运行结束时才首次写结果。

### 3. 逐条判读和补标

阅读 [screening-rubric.md](references/screening-rubric.md)。将 `decisions.template.json` 复制为 `/app/work/screening/decisions.json`，逐条替换所有占位内容：

- 先应用硬性排除，再标 `direct/indirect/unrelated`、`keep/pending/exclude` 和证据角色。
- 按 0–4 锚点填写 `question/object/method/evidence/scope`，不要为了抬高某篇而事后调分。
- 每条至少写一个 `source_path + field + quote + supports`；`quote` 必须在该条 `original` 的声明字段中逐字出现。
- 写清采纳或排除的具体理由和 0–1 置信度。待定必须列出关键信息缺口及补标条件。
- 标题或摘要缺失时使用实际存在的字段，不得填貌似合理的虚构引文。

任务材料含全文或附件时，在实际读取后补充页码、表图或段落定位；访问失败时记录真实错误，不宣称读过全文。

### 4. 处理重复、版本与冲突

逐一检查所有 `duplicate_group_id`，将 `unreviewed` 改为：

- `canonical`：同一作品版本组中的主记录，`canonical_record_id` 指向自身。
- `variant`：重复导出或实质相同版本，指向同组唯一 `canonical`，以 `exclude + duplicate_variant` 留在全量审计中，不占核心名额。
- `same_study_distinct_report`：同研究但问题、数据、结局或分析实质不同，`canonical_record_id` 指向自身，分别保留判断。
- `unique`：检查后确认独立。

不能确认版本关系时保持待定并说明，不得强行归并。评审意见或冲突标签是输入证据而非答案；按原文裁定为 `resolved/unresolved`，记录意见 ID 和理由。`unresolved` 必须另填布尔值 `affects_decision`，只有未解决且影响纳排的冲突才强制待定；不影响纳排的元数据冲突仍需展示。

### 5. 机械校验并排序

按当前任务读取到的 `k` 执行；未指定 `k` 时省略 `--k`，不要自造截断值。显式 `--k 0` 返回空核心列表但保留全量审计；负数会被拒绝：

```bash
python3 /skills/weekly-skill/scripts/screening.py rank --inventory /app/work/screening/inventory.json --decisions /app/work/screening/decisions.json --out /app/work/screening/ranked.json
# 仅在任务明确给出 k 时添加：--k 实际数值
```

脚本会拒绝未知/重复/遗漏 ID、缺失理由、非法维度、伪造引文、未审重复组和未解决冲突误保留。修复真实判断问题，不要绕过校验。

`ranked.json` 采用直接/间接分层后的确定性排序，核心名额排除版本变体，保留全量待定/排除和显式同分组。确认任务另有排序或平局规则时，以任务为准并在结果中记录实际规则。

### 6. 映射到原输出契约

将排序审计映射到 `/app/output/result.json`，不是把通用 `ranked.json` 盲目改名。结果至少反映：

- 正确输入标识、候选元数据与来源定位。
- 全量保留、待定、排除及其逐条证据、理由和置信度。
- 主结果/优先阅读列表、实际 `k`、五维权重、分数、同分组与平局处理。
- 版本变体与规范版关系、同研究独立报告和冲突裁定。
- 运行状态、已完成/未完成部分、材料缺失、权限/接口异常和不确定性。
- 给定查询及其实际执行状态、有限快照的遗漏边界、真实处理/修改记录。

若原契约占用了同名字段，忠实采用原字段和允许值；不要把额外审计字段放入禁止附加属性的对象。全量审计可另存 `/app/output/screening-audit.json`，同时确认契约是否要求或允许该附属文件。

### 7. 独立复核

运行：

```bash
python3 /skills/weekly-skill/scripts/screening.py check --inventory /app/work/screening/inventory.json --ranked /app/work/screening/ranked.json --result /app/output/result.json
```

再逐项检查 [runtime-and-output.md](references/runtime-and-output.md)。`check` 会重验逐条决定、递归 JSON Schema、标准结果列表的覆盖/顺序/证据/理由、核心列表和 `k`；部分完成或未确认候选的交付不能标记为通过。非标准字段或不可机读契约会给出警告，必须人工补核，不能把有警告解释为所有语义均已机器证明。

特别核对：输入数=决定数；所有原始 ID 可追溯；关键直接证据位于前列；待定金确有缺口且数量没有被惰性放大；版本变体没有挤占核心名额；结果没有声称全局召回或虚构人工复核。

## 异常处理

| 情况 | 处理 |
|---|---|
| 候选集为空 | 按契约返回合法空主结果和输入范围，状态诚实，不制造文献 |
| 摘要/年份缺失 | 标出缺失字段，用现有证据完成可判断部分；关键缺口进入待定 |
| 来源无权限/接口失败 | 记录实际入口、错误和受影响记录，保持部分完成，不伪造内容 |
| 标准互相冲突 | 显式列出冲突；遵循任务优先级，无法裁定且影响纳排时待定 |
| 大量同分 | 保留同分组，使用已声明的确定性平局规则 |
| 中途预算不足 | 保留已校验的部分结果、未完成 ID 和具体限制，不将部分结果标为完整 |

## 适用范围与资源

适用于有限候选文献列表及附带证据的相关性筛选、分层、去重排序和复核辅助；不声称替代系统综述双人纳排或计算未提供候选的全局召回。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/screening.py`：盘点、证据绑定校验、稳定排序与通用结果检查。
- `references/screening-rubric.md`：标签边界、评分锚点、版本冲突规则。
- `references/runtime-and-output.md`：路径、状态和契约核验。
- `references/minimal-example.md`：明确标注为合成示意的最小输入、调用和输出，非正式答案。
