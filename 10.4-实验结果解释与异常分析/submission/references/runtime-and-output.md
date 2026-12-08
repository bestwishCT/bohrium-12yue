# 运行路径、状态与提交前自查

## 路径约定

- 输入：`/input/case.json`、`/input/task.md`（先读，契约优先）。
- 中间：`/app/work/interpret/`（stats.json、interpretation.json、audit.json、mapping.md）。
- 最终：`/app/output/result.json`，含正确 `case_id` 与原 `output_contract` 全部字段。
- Skill 安装位置：`/skills/weekly-skill/`；脚本用 `python3` 直接运行，无第三方依赖。

## 状态诚实性

- `status` 如实反映 complete / partial / failed；部分完成不能通过 `check` 终检。
- flagged_total 与重算一致；未解释异常与数据问题如实 surfaced。
- 不编造读数、原因、重复、对照或基准分数；相关≠因果风险必须写明。

## 提交前自查清单

1. `case_id` 与输入一致；契约字段名、类型、枚举、嵌套结构未被通用模板覆盖。
2. 五段齐全：trends/anomalies/causes/recheck_steps/followups。
3. 每个序列有趋势；方向/斜率与重算一致。
4. 每个标记异常被处理；deviation/method/threshold 与重算一致；正常波动未被标异常。
5. 原因有逐字证据、排除证据、相关风险与可证伪检验；复核步骤指向真实定位。
6. data_issues 逐条覆盖重算问题；unexplained 与 uncertainty 如实。
7. flagged_total 与重算一致；无虚构结果。
8. `check` 输出 `checked`；`checked_with_warnings` 时逐条人工补核。

## 复核方式

第二个人凭 case.json 重跑 `stats` 应得到字节一致统计；凭 interpretation.json 重跑 `validate` 应得到相同审计；凭结果重跑 `check` 应得到相同结论。
