---
name: material-grounded-paper-writing
description: Write editable academic paper sections strictly from given research materials, with per-claim verbatim evidence binding, number grounding, citation-support checks, required-section coverage, locked-text preservation and honest partial status. Use for 学术论文写作、材料转写、结果段与图注撰写、章节稿生成、引用对应核对, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json and an editable manuscript.
---

# 学术论文写作：材料转写与事实绑定

## 目标

把给定科研材料转写成结构完整、可继续编辑的章节稿：每条事实性论断绑定逐字材料证据，每个数字可回查来源，每条引用真正支撑所在论断，章节齐备，锁定文本逐字保留。不补造材料外事实、数据或文献。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际材料文件（docx/pdf/csv/图片按实际可用工具解析；读不到就如实记录，不凭文件名猜内容）。个案的章节要求、字数、体裁、引用格式与 `output_contract` 优先于本 Skill 默认值。
2. 稿件中每个数字、单位、样本量、显著性标记必须能在被引用材料原文中找到；找不到就不写，或写入 `open_issues` 待人工确认。
3. 每条引用必须对应输入参考文献列表中的真实条目，且该论断至少有一条来自该条目（标题/摘要/给定全文）的逐字引文支撑。禁止装饰性引用与引用错配。
4. 材料冲突、缺口、无法解析的内容进入 `open_issues` 与 `uncertainties`，不得静默取舍或补全。
5. 中间文件放 `/app/work`，最终产物放 `/app/output`：`result.json`（含 `case_id` 与原 `output_contract` 全部字段）+ 可编辑 `manuscript.md`（保留章节层级与引用标记）。尽早保存诚实的部分结果。

## 执行流程

### 1. 建立材料索引

```bash
python3 /skills/weekly-skill/scripts/paperwrite.py index --case /input/case.json --out /app/work/paper
```

生成 `inventory.json`（材料/文献/章节盘点）与 `manuscript.template.json`（全章节骨架，非答案）。逐项核对材料 ID、路径与总数是否就是任务给定材料全集；确认后把 `material_selection_verified` 置 `true`。定位错误时按原始输入手工重建同结构盘点，不得改输入迁就脚本。未确认盘点会被 `check` 拒绝。

若案例材料在独立文件中，先把实际读取到的文本整理进 `inventory.json` 的 `materials[].text`（保留 `source_path` 指向真实文件与位置），再确认。

### 2. 逐章写作并绑定证据

按 [writing-rubric.md](references/writing-rubric.md) 撰写。对每个章节：

- 正文写入 `sections[].text`，保留标题层级；论断逐条登记到 `claims`，`claims[].text` 必须是正文中的逐字子串。
- 每条论断至少一条 `evidence: {source_id, quote}`；`quote` 必须在对应材料或参考文献文本中逐字出现。
- 论断中的数字必须出现在被引来源文本中；趋势不得写成因果，材料未报告的显著性不得添加。
- 引用写 `citations: [ref_id]`，并附该文献的逐字证据引文。
- 材料不足处用任务允许的标注方式显式标记，并同步登记 `open_issues`。

### 3. 一致性与锁定检查

```bash
python3 /skills/weekly-skill/scripts/paperwrite.py check \
  --inventory /app/work/paper/inventory.json \
  --manuscript /app/work/paper/manuscript.json \
  --result /app/output/result.json
```

脚本硬校验：章节全覆盖、无占位符、论断逐字在正文、证据逐字在来源、数字有据、引用存在且被证据支撑、`locked_texts` 逐字保留、`complete` 状态不得带未决事项。失败就修稿件，不得绕过校验或放宽证据。

### 4. 映射输出契约

把稿件映射到 `/app/output/result.json`：正确 `case_id`、主结果（稿件或结构化章节）、事实与来源映射、修改/版本记录、状态与不确定性。原契约字段名、类型、枚举优先；不得把额外字段塞进禁止附加属性的对象。同时导出 `manuscript.md` 供作者直接编辑。

### 5. 交付前自查

对照 [runtime-and-output.md](references/runtime-and-output.md)：输入数=材料数；每条论断可回溯；摘要与结果数字一致；方法与材料步骤一致；缺项已显式标注；部分完成不得标 `complete`。

## 异常处理

| 情况 | 处理 |
|---|---|
| 材料为空/无法解析 | 记录真实错误与受影响章节，交付可完成部分，状态 `partial` |
| 材料口径冲突 | 列出冲突双方原文位置，按任务优先级取舍并记录，无法裁定进 `open_issues` |
| 文献取不到全文 | 只用已给标题/摘要证据，注明实际阅读范围，不宣称读过全文 |
| 章节要求缺失 | 用任务/模板显式要求；两者皆无时按学科通用结构并声明假设 |
| 预算不足 | 保留已校验部分稿、未完成章节清单与具体限制 |

## 适用范围与资源

适用于给定材料内的章节稿生成、改写与一致性复核；不做无材料依据的自由创作，不声称替代同行评审。

- Python 3.9+ 标准库，无网络与第三方依赖。
- `scripts/paperwrite.py`：材料盘点、证据/数字/引用/锁定/状态硬校验。
- `references/writing-rubric.md`：论断-证据绑定规则、数字与引用规范、章节详略。
- `references/runtime-and-output.md`：路径、契约与自查清单。
- `references/minimal-example.md`：合成最小示例（明确标注为示意，非正式案例答案）。
