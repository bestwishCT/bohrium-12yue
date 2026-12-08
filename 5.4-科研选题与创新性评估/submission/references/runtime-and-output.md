# 运行与输出契约

## 路径与事实边界

- 只从 `/input/case.json`、`/input/task.md` 及真实关联材料读取；不假设学科、设想内容或论文内容。
- 中间文件（inventory/assessment/audit）放 `/app/work`；最终结果放 `/app/output`。
- `/app/output/result.json` 含正确 `case_id` 与原 `output_contract` 全部字段；类型、枚举、嵌套以当前输入为准。`audit.json` 是中间件，须忠实映射。

## 标准结果结构（契约未另行规定时）

```
case_id, status, scope_statement,
problem_definition{object, variables, baseline, expected_outcome, falsifiable_condition, statement},
comparison_matrix[]（五维 + comparable + reason + 逐字证据）,
novelty_claims[]（type/verdict/boundary，内嵌 covered_by 或 nearest_work_quotes 逐字引文）,
feasibility{premises[]（三态 + 证据）, verdict, conditions, risks, rationale},
conflicts[], unused_sources[], uncertainty[]
```

## 状态与异常

- 空来源：比较/冲突为空；新颖性只能 undetermined；前提只能 assumed/unknown；不虚构文献。
- 文献过少：如实说明证据不足，不硬判新颖。
- 部分完成：用契约允许状态并列出未完成项；终检不把 partial 标为通过。
- 自动提取不等于全集确认：核对路径、ID、总数后才设 `sources_verified=true`。
- 结果中不得把 assumed 前提升级为 supported，不得篡改 verdict；终检与审计逐项比对。

## 提交前自查

1. 问题定义六项齐全、可证伪。
2. 每个来源进比较矩阵或 unused_sources；比较五维齐全、逐字证据。
3. 每条新颖性判定有覆盖证据或最近工作对比与边界；无绝对化断言。
4. 可行性前提三态清晰；结论受前提约束；条件与风险齐全。
5. 冲突双方并列；每条判断回链逐字原文或明确标为假设。
6. 无凭据、无虚构基准分数、无预制正式答案。
7. 运行 `check --inventory ... --audit ... --result ...`；非标准契约警告须人工补核。
