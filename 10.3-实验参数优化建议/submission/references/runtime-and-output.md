# 运行路径、状态与提交前自查

## 路径约定

- 输入：`/input/case.json`、`/input/task.md`（先读，契约优先）。
- 中间：`/app/work/params/`（domains.json、proposal.json、audit.json、mapping.md）。
- 最终：`/app/output/result.json`，含正确 `case_id` 与原 `output_contract` 全部字段。
- Skill 安装位置：`/skills/weekly-skill/`；脚本用 `python3` 直接运行，无第三方依赖。

## 状态诚实性

- `status` 如实反映 complete / partial / failed；部分完成不能通过 `check` 终检。
- 提案状态 executable / needs_confirmation / infeasible 必须与脚本重算一致。
- 预测标 predicted 并带不确定度；measured 必须溯源历史。成本与货期是组织方前瞻契约，不声称实测响应。

## 提交前自查清单

1. `case_id` 与输入一致；契约字段名、类型、枚举、嵌套结构未被通用模板覆盖。
2. grid_size 与 feasible_values 与重算一致。
3. 每个建议值在可行域内；域外值只以 needs_human_confirmation 存在并挂阻断确认。
4. constraint_check 与重算边界一致；basis.quote 逐字可查。
5. predicted 带不确定度与历史引用；measured 逐值溯源；无编造结果。
6. 搜索策略有停止判据与可行初始点；n_runs = rounds×points_per_round。
7. 成本/时间申报与重算一致；超限有阻断确认；无虚构基准分数。
8. `check` 输出 `checked`；`checked_with_warnings` 时逐条人工补核。

## 复核方式

第二个人凭 case.json 重跑 `domains` 应得到字节一致的可行域；凭 proposal.json 重跑 `validate` 应得到相同审计；凭结果重跑 `check` 应得到相同结论。
