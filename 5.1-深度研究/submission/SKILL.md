---
name: deep-research-evidence-synthesis
description: Run auditable deep research on a fixed literature snapshot - decompose the research question into dependent subquestions, plan searches with stop conditions, record every tool call with parameters and failures, build a verbatim evidence matrix, and synthesize conclusions that back-link to input quotes while presenting conflicts and bounded research gaps. Use for 深度研究、deep research、文献证据综合、研究问题拆解、检索规划、证据回链、冲突证据处理, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 深度研究：问题拆解、检索留痕与证据综合

## 目标

把一段多步研究任务变成可复核的链路：问题拆解 → 检索规划 → 工具调用留痕 → 证据矩阵 → 带边界的综合结论。只使用实际输入材料；每条结论回链到具体来源的逐字引文；冲突如实并列；研究空白必须有检索记录或证据支撑，不把"没检索到"写成"无人研究"。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际关联材料。当前案例的研究问题、来源范围、`output_contract` 优先于本 Skill 的通用默认值。
2. 只引用真实输入中的连续原文。不得补造文献、检索返回、工具执行记录或基准分数。
3. 每个输入来源要么进入证据矩阵，要么在 `unused_sources` 中给出理由；每个子问题要么有结论，要么在 `uncovered_subquestions` 中说明原因。不得静默漏项。
4. `/app/output/result.json` 必须含正确 `case_id` 和原 `output_contract` 的全部字段，保持字段名、类型、枚举和嵌套结构。
5. 中间文件放 `/app/work`，最终结果放 `/app/output`。尽早保存诚实的部分结果，再增量完善。
6. 有限快照不得声称全局召回、穷尽检索或"尚无人研究"；脚本会拒绝这类绝对化表述。

## 执行流程

### 1. 读取输入并盘点来源

记录研究问题、对象、比较关系、时间范围、证据要求与输出契约。创建目录后运行：

```bash
python3 /skills/weekly-skill/scripts/deep_research.py extract --case /input/case.json --out /app/work/dr
```

脚本仅依赖 Python 3.9+ 标准库，生成 `/app/work/dr/inventory.json`（全部来源、定位、ID、年份与元数据缺口）。逐条核对 `sources_path`、每个 ID 与总数确为任务指定来源全集后，才把 `sources_verified` 改为 `true`；定位错误时显式传 `--sources-path '$.input.sources'` 或按原输入手工建立同结构盘点。未确认盘点会被 `assemble` 与 `check` 拒绝。

### 2. 先保存可恢复的部分结果

按当前案例 `output_contract` 创建 `/app/output/result.json` 骨架：正确 `case_id`、契约允许的部分状态、已有字段与"尚待综合"的限制。之后每有有效中间成果就更新。

### 3. 拆解问题、规划检索、如实记录工具调用

阅读 [research-playbook.md](references/research-playbook.md)，在 `/app/work/dr/analysis.json` 中填写：

- `subquestions`：识别对象/机制/方法/时间/比较关系，每条含 `id、question、aspect、depends_on、rationale`；依赖必须无环。
- `search_plan`：每步含 `step_id、subquestion_id、query、sources_scope、order、stop_condition、status`。`executed` 必须引用真实 `tool_call_ids`；给定但未执行的查询标 `provided_not_executed`，不得声称返回结果。
- `tool_calls`：每次调用记录 `call_id、tool、parameters、status、result_summary、returned_source_ids`；失败必须写真实 `error`，重试写 `retry_of`。
- `evidence`：每条含 `evidence_id、source_id、field、quote、subquestion_ids`；`quote` 必须在该来源声明字段中逐字出现。
- `conclusions`：每条含 `conclusion_id、subquestion_ids、text、kind(fact/inference/undetermined)、evidence_refs、confidence(0..1)、uncertainty`。推断与无法确定项必须写明边界；事实也必须回链证据。
- `conflicts`：结论相反的证据并列登记，`evidence_refs` 须来自至少两个不同来源；写明 `resolved/unresolved` 与取舍理由，不得只取一方。
- `gaps`：`search_gap` 必须引用实际执行且返回为空的检索步；`evidence_gap` 必须引用指出未决问题的证据。都要写 `scope_note` 限定范围。
- `unused_sources` 与 `uncovered_subquestions`：补齐全部来源与子问题的去向。

材料含全文/附件时，实际读取后补充页码或段落定位；访问失败记录真实错误，不宣称读过。

### 4. 机械校验并生成审计

```bash
python3 /skills/weekly-skill/scripts/deep_research.py assemble --inventory /app/work/dr/inventory.json --analysis /app/work/dr/analysis.json --out /app/work/dr/audit.json
```

脚本拒绝：未知/重复 ID、依赖环、伪造来源、非逐字引文、无证据结论、执行状态与留痕不符、失败无错误记录、单来源"冲突"、无支撑空白、越界置信度、绝对化断言、来源或子问题漏项。修复真实判断问题，不要绕过校验。

### 5. 映射到原输出契约

把审计内容忠实映射到 `/app/output/result.json`，不是盲目改名。标准结构包含 `case_id、status、subquestions、search_plan、tool_calls、evidence、conclusions、conflicts、gaps、unused_sources、uncertainty、scope_statement`；每条结论条目内嵌入其证据的逐字引文（如 `evidence_quotes`），使结论在结果内即可回链。原契约占用同名字段时以原契约为准。

### 6. 独立复核

```bash
python3 /skills/weekly-skill/scripts/deep_research.py check --inventory /app/work/dr/inventory.json --audit /app/work/dr/audit.json --result /app/output/result.json
```

再逐项核对 [runtime-and-output.md](references/runtime-and-output.md)。`check` 重验：六类要点齐全、结论/证据/空白 ID 与审计一致、结论内含逐字引文、执行状态一致、全部来源可追溯、递归 JSON Schema、诚实状态。非标准契约给出警告，须人工补核。

## 异常处理

| 情况 | 处理 |
|---|---|
| 来源为空 | 返回合法空结果与输入范围，状态诚实，不制造文献或结论 |
| 检索返回为空 | 记录真实空返回；只能作为限定范围内的 `search_gap`，不写成全局空白 |
| 工具报错/限流/PDF 解析失败 | 记录实际参数、错误与重试；受影响子问题列入 uncovered 并说明 |
| 证据互相冲突 | 双方并列登记，写明取舍或保持 unresolved，不静默取一方 |
| 元数据缺失 | 标出缺失字段，用现有证据完成可判断部分 |
| 预算不足 | 保留已校验部分结果、未完成子问题与具体限制，不标为完整 |

## 适用范围与资源

适用于给定有限文献快照上的深度研究组织与证据综合；不做单篇逐句精读、方法学审查或全文翻译，不声称实时数据库接入或全局召回。

- Python 3.9+，无第三方依赖、无网络访问。
- `scripts/deep_research.py`：`extract / assemble / check` 三个子命令。
- `references/research-playbook.md`：拆解维度、检索规划规则、证据与冲突/空白判据。
- `references/runtime-and-output.md`：路径、状态、契约与提交前自查。
- `references/minimal-example.md`：明确标注为合成示意的最小输入、调用与输出，非正式答案。
