# 运行与输出契约

## 路径与事实边界

- 只从 `/input/case.json`、`/input/task.md` 及其真实关联材料读取任务；不假设案例名称、学科或论文内容。
- 中间盘点、分析表与审计放 `/app/work`；最终实际结果放 `/app/output`。
- `/app/output/result.json` 必须含正确 `case_id` 与原 `output_contract` 全部字段；类型、枚举、命名与嵌套结构以当前输入为准。
- `audit.json` 是机械审计中间件，不自动替代当前案例的结果结构；忠实映射后再交付。

## 标准结果结构（契约未另行规定时）

```
case_id, status, scope_statement,
subquestions[], search_plan[], tool_calls[],
evidence[], conclusions[]（每条内嵌逐字 evidence_quotes）,
conflicts[], gaps[], unused_sources[], uncovered_subquestions[],
uncertainty[]
```

- `status` 诚实：`complete` 仅在全部来源与子问题都有去向、且校验通过时使用；部分完成用契约允许的 partial 类状态并列出未完成项。
- 六类要点必须齐全：问题拆解、检索覆盖、证据回链、冲突证据、综合结论、研究空白。冲突/空白在材料中不存在时可为空数组，但键必须存在并说明确已检查。

## 状态与异常

- 空来源集：输出合法空结果与"未提供来源"的说明；不得虚构文献或结论。
- 检索为空：记录真实空返回，只能作限定范围的 search_gap。
- 无权限/接口异常/解析失败：记录实际入口、参数、错误与受影响部分；不声称读过未访问内容。
- 自动提取不等于全集已确认：逐条核对路径、ID 与总数后才设 `sources_verified=true`；脚本阻止未确认盘点进入组装与终检。
- 部分完成不是全部完成；程序运行成功不等于科学判断完成。

## 提交前自查

1. 全部来源可追溯：证据矩阵或 unused_sources 覆盖每一个原始 ID。
2. 每条结论有逐字引文回链；推断与无法确定项写明边界。
3. 冲突双方并列且定位齐全；空白有执行检索记录或证据支撑。
4. executed 与 provided_not_executed 区分清楚；失败与重试有真实记录。
5. 无绝对化断言、无凭据、无虚构基准分数、无预制正式答案。
6. 运行 `check --inventory ... --audit ... --result ...`；非标准契约的警告须人工补核，不能把警告解释为全部语义已机器证明。
