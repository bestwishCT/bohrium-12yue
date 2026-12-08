# 运行时路径、状态与提交前自查

## 路径

| 用途 | 路径 |
|---|---|
| 原始输入 | `/input/case.json`、`/input/task.md` |
| 中间工作区 | `/app/work/patents/`（inventory.json、analysis.template.json、analysis.json、report.json） |
| 最终结果 | `/app/output/result.json`（含 `case_id` 与原 `output_contract` 全部字段） |
| Skill 脚本 | `/skills/weekly-skill/scripts/patents.py` |

## 状态口径

- `complete`：全部专利有族/standalone 处置与法律状态条目，授权清单覆盖全部来源，风险旗标已计算。
- 部分完成：如实写明已完成记录与未完成清单；部分结果不得通过 `check` 最终门禁。
- 空输入：合法空报告；不补造专利。
- 法律状态 unknown 是诚实结论，不是失败；但必须写 note。

## 提交前自查清单

1. `inventory_verified=true`；来源、分级、记录数、号码与输入逐条对齐；as_of 正确。
2. 每件专利恰好一个族或 standalone；shared_priority 族有共同优先权号；口径已声明。
3. 每件专利有法律状态条目；非 unknown 有逐字证据与查询日期；滞后天数与重算一致。
4. 红源无引文、有降级方案；黄源引文带署名；official_record 仅绿源。
5. 权利要求与主题命中指针真实、引文逐字可定位。
6. 号码/分类号问题全部进入旗标，不被吞掉。
7. `check` 全量重算通过；契约 Schema、case_id、诚实状态、全量 P/T ID 可追溯。
8. 重复运行字节一致；没有把转载页面当登记依据、没有声称穷尽同族或当前官方状态。
