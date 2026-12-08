# 运行时路径、状态与提交前自查

## 路径

| 用途 | 路径 |
|---|---|
| 原始输入 | `/input/case.json`、`/input/task.md` |
| 中间工作区 | `/app/work/tracking/`（inventory.json、relevance.template.json、relevance.json、increment.json） |
| 最终结果 | `/app/output/result.json`（含 `case_id` 与原 `output_contract` 全部字段） |
| Skill 脚本 | `/skills/weekly-skill/scripts/tracking.py` |

## 状态口径

- `complete`：全部抓取记录已有处置，增量、提醒与新快照已生成并通过重算比对。
- 部分完成：如实写明已完成窗口/记录与未完成部分；部分结果不得通过 `check` 最终门禁。
- 空窗口：合法空增量，水位照常推进。
- 来源失败：记录实际失败来源与查询；本窗结论只覆盖实际取回的快照。

## 提交前自查清单

1. `inventory_verified=true`；窗口、上一水位、seen 键表、每条记录源路径与输入逐条对齐。
2. 每条记录恰好一个处置；相关性判定全量覆盖且引文逐字可定位。
3. 窗口衔接成立，或补抓已显式声明并写入不确定性。
4. 提醒分组、优先级与 `max_alerts`/deferred 一致；重复与撤稿重复通知被抑制。
5. 新快照水位 = 窗终点；seen 版本/别名合并正确。
6. `check` 全量重算比对通过；契约 Schema、`case_id`、诚实状态、全量 ID 可追溯。
7. 重跑 `diff` 字节一致；以新快照重放同批抓取无二次推送。
8. 没有补造文献、入库日期、抓取执行记录或基准分数。
