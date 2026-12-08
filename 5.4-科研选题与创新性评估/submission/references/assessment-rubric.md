# 选题评估口径与判定锚点

## 1. 研究问题定义（六项齐全）

- `object`：研究对象与边界（人群/材料/系统/数据）。
- `variables`：关键变量与操作化方式。
- `baseline`：比较基线（现有方法/条件）。
- `expected_outcome`：预期结论的方向与量级。
- `falsifiable_condition`：什么观测结果会推翻预期（可证伪条件）。
- `statement`：一句可检验的问题陈述。

缺任何一项都不算可检验问题；脚本逐项检查非空。

## 2. 已有工作比较矩阵

每个相关来源按五维填写：`task / method / data / evaluation / conclusion`。原文未报告的维度写"原文未报告"，不得补造。`comparable` 标明能否与设想直接比较，`reason` 说明原因（对象不同、指标不同、数据不可比等）。每条至少一条逐字证据。真正相近的工作必须进入矩阵；不相关的来源进 `unused_sources` 并写理由。

## 3. 创新点识别（类型 × 判定）

类型：`method`（方法创新）/ `data`（数据创新）/ `application_transfer`（场景迁移）/ `conclusion_correction`（结论修正）。场景迁移不得冒充理论创新。

判定锚点：

- `covered`：已有工作逐字覆盖了该创新陈述的核心；`covered_by` 给出来源+字段+引文，`boundary` 写清覆盖到什么程度。
- `partial`：部分覆盖；`covered_by` 指出已覆盖部分，`boundary` 写清剩余增量。
- `novel_within_snapshot`：快照内未见覆盖；`nearest_work_ids` 列出比较矩阵中最近的工作，`boundary` 逐条说明与它们的差异。仅在快照范围内成立，不得写成全局首创。
- `undetermined`：证据不足；写明缺什么证据、如何补。

禁止"国际首创/尚无人研究/填补空白"式绝对断言；脚本词表拦截（明确否定的边界声明除外）。

## 4. 可行性判断（前提三态 + 受约束结论）

前提覆盖数据、算力、实验条件、时间窗口、人员能力等，逐条标：

- `supported`：有输入中的逐字证据。
- `assumed`：显式假设，无证据但明确声明。
- `unknown`：未知，需补充信息。

结论约束（脚本强制）：

- 存在 `assumed` 前提 → 不得给无条件 `feasible`。
- 存在 `unknown` 前提 → 只能 `undetermined` 或 `feasible_with_conditions`。
- `feasible_with_conditions` → 必须列非空 `conditions`。
- `feasible` / `feasible_with_conditions` → 必须列非空 `risks`（失败风险）。
- `rationale` 说明推理；每个前提可回指证据或被明确标为假设/未知。

## 5. 冲突证据与全量去向

相反结论用 `conflicts` 并列登记，证据来自至少两个不同来源，写 `resolved/unresolved` 与取舍理由，避免只报告支持性证据。每个输入来源要么进比较矩阵，要么进 `unused_sources` 写理由；脚本对漏项拒绝。
