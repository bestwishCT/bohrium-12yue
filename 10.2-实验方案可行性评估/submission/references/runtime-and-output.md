# 运行路径、状态与提交前自查

## 路径约定

- 输入：`/input/case.json`、`/input/task.md`（先读，契约优先）。
- 中间：`/app/work/review/`（inventory.json、review.template.json、review.json、audit.json、mapping.md）。
- 最终：`/app/output/result.json`，含正确 `case_id` 与原 `output_contract` 全部字段。
- Skill 安装位置：`/skills/weekly-skill/`；脚本用 `python3` 直接运行，无第三方依赖。

## 状态诚实性

- `status` 如实反映 complete / partial / failed；部分完成不能通过 `check` 终检。
- 每版本结论只能取 feasible / conditional / infeasible，且必须与脚本推导一致。
- 材料缺失、无法判断、运行失败分别说明；货期与排期是组织方前瞻契约，不声称实测供应商响应。

## 提交前自查清单

1. `case_id` 与输入一致；契约字段名、类型、枚举、嵌套结构未被通用模板覆盖。
2. 每个 plan_id@version 恰好一份审查；每版本七类检查项齐全。
3. pass/conditional/fail 均有方案原文逐字定位与案例证据；空章节没有 pass。
4. 资源四态有清单行支撑；procure 到货日 ≤ 需求日；available 不超库存与排期。
5. 时间四分量溯源方案；total_days 与 finish_day 与重算一致；超时间窗有 conditional/fail。
6. 伦理未批没有 pass；越界参数没有 pass。
7. 结论等于推导结论；conditional 有具体条件；无虚构审批、报价或基准分数。
8. `check` 输出 `checked`；`checked_with_warnings` 时逐条人工补核。

## 复核方式

第二个人凭 `/app/work/review/review.json` 与 `audit.json` 重跑 `validate` 应得到字节一致审计；凭结果中的审查表重跑 `check` 应得到相同结论。
