# 运行时路径、状态与提交前自查

## 路径

| 用途 | 路径 |
|---|---|
| 原始输入 | `/input/case.json`、`/input/task.md` |
| 中间工作区 | `/app/work/coverage/`（inventory.json、hitmatrix.template.json、hits.json、coverage.json） |
| 最终结果 | `/app/output/result.json`（含 `case_id` 与原 `output_contract` 全部字段） |
| Skill 脚本 | `/skills/weekly-skill/scripts/coverage.py` |

## 状态口径

- `complete`：参考集全部条目有显式状态，覆盖率、归因与补检审计已生成并通过重算比对。
- 部分完成：如实写明已完成条目与未完成 ref 清单；部分结果不得通过 `check` 最终门禁。
- 空参考集：分母 0、覆盖率 null 的合法空交付。
- 来源失败/未执行查询：如实记录；不得冒充已执行。

## 提交前自查清单

1. `inventory_verified=true`；参考集条数、ref_id、运行与查询式和输入逐条对齐；冻结哈希未变。
2. 每条参考恰好一个状态；hit 指针可定位且判据复核通过；manual 命中双侧证据逐字可定位。
3. 每条 miss 有类别、examined_runs、逐字证据与解释；time_window 归因与真实窗口一致。
4. 排除仅来自政策允许的状态且附理由；条目未被删除。
5. 覆盖率/遗漏率与重算一致；空分母为 null。
6. 补检收益逐运行计量；零收益运行被点名；stop_rule 残余数与实际一致。
7. `check` 全量重算通过；契约 Schema、case_id、诚实状态、全量 ref_id 可追溯。
8. 重复运行字节一致；没有补造命中、归因、执行记录或基准分数。
