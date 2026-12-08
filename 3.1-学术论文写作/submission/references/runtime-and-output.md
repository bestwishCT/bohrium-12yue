# 运行时路径与输出自查

## 路径

- 输入：`/input/case.json`、`/input/task.md`；材料按案例声明路径读取。
- 工作区：`/app/work/paper/`（inventory.json、manuscript.template.json、manuscript.json）。
- 交付：`/app/output/result.json`、`/app/output/manuscript.md`（可编辑稿）。
- Skill 挂载：`/skills/weekly-skill/`。

## result.json 要点

- `case_id` 与输入一致。
- 原 `output_contract` 的全部字段，字段名/类型/枚举/嵌套不变。
- 主结果：稿件正文或结构化章节（按契约）。
- 事实与来源映射：论断→证据（source_id + 逐字 quote + 位置）。
- 版本与边界：修改记录、`open_issues`、`uncertainties`、材料缺口与异常。
- 状态诚实：部分完成不得写 complete。

## 交付前自查清单

1. 材料盘点数 = 输入材料数；`material_selection_verified` 为 true 且确实逐条核对过。
2. 必需章节全覆盖；无占位符；字数满足任务范围。
3. 每条论断：正文逐字子串 + 证据逐字在来源 + 数字有据。
4. 每条引用：条目存在 + 有该文献逐字支撑引文。
5. `locked_texts` 逐字保留；授权外章节未被改动。
6. 摘要/结果/方法之间无数字与口径冲突。
7. `check` 通过；有警告时人工补核，不把警告解释为语义已证明。
8. 不声称未做过的检索、全文读取、人工复核或基准分数。
