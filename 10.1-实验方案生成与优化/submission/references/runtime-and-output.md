# 运行路径、状态与提交前自查

## 路径约定

- 输入：`/input/case.json`、`/input/task.md`（先读，契约优先）。
- 中间：`/app/work/plan/`（inventory.json、plan.template.json、plan.json、audit.json、mapping.md）。
- 最终：`/app/output/result.json`，含正确 `case_id` 与原 `output_contract` 全部字段。
- Skill 安装位置：`/skills/weekly-skill/`；脚本用 `python3` 直接运行，无第三方依赖。

## 状态诚实性

- `status`（或契约等价字段）如实反映 complete / partial / failed；部分完成不能通过 `check` 终检。
- `plan_status` 只能取 `executable` 或 `needs_confirmation`，且必须与脚本重算一致。
- 材料缺失、无法判断、运行失败分别说明；不得用"已确认""已复核"描述未发生的动作。

## 提交前自查清单

1. `case_id` 与输入一致；契约字段名、类型、枚举、嵌套结构未被通用模板覆盖。
2. 六要素齐全：假设变量、对照、步骤设备材料、时间成本、参数范围、风险异常。
3. 每个参数与对照的 `basis.quote` 能在输入中逐字找到。
4. `computed.total_duration_hours` 与 `computed.material_cost` 与审计一致。
5. 阻断确认项全部出现在结果的确认项字段；无待确认内容被写成可执行事实。
6. 无虚构文献、报价、预实验数据、基准分数；不确定性/限制字段非空或如实为空。
7. `check` 输出 `checked`；`checked_with_warnings` 时逐条人工补核警告项。

## 复核方式

第二个人凭 `/app/work/plan/plan.json` 与 `audit.json` 重跑 `validate` 应得到字节一致的审计；凭结果中的方案重跑 `check` 应得到相同结论。
