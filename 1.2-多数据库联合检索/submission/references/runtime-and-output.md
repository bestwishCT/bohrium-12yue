# 运行时路径、状态与提交前自查

## 路径

| 用途 | 路径 |
|---|---|
| 原始输入 | `/input/case.json`、`/input/task.md` |
| 中间工作区 | `/app/work/federation/`（inventory.json、merge.template.json、decisions.json、merged.json） |
| 最终结果 | `/app/output/result.json`（含 `case_id` 与原 `output_contract` 全部字段） |
| 可选全量审计 | `/app/output/merge-audit.json`（仅当契约要求或允许） |
| Skill 脚本 | `/skills/weekly-skill/scripts/federation.py` |

## 状态口径

- `complete`：全部输入记录已归并、全部冲突已裁定、覆盖报告已生成。
- 部分完成：如实写明已完成的库/簇与未完成部分及原因；部分结果不得通过 `check` 的最终门禁。
- 空输入：合法空记录集 + 空覆盖报告，状态诚实。
- 库失败：保留库条目、实际状态与查询，进入 `failed_databases`；不伪造响应。

## 提交前自查清单

1. `inventory_verified=true` 且库数、每库记录数、每条 `source_path` 与原始输入逐条对齐。
2. 每条原始记录恰好属于一个簇；`merge` 与 `check` 均无错误。
3. 每个非空合并字段都有 provenance，且指针、raw_key、取值与原始记录一致。
4. 每个身份字段冲突都有裁定；裁定值真实存在于成员记录。
5. 失败库、缺失字段、仅单库收录的簇都在结果中明确说出。
6. `result.json` 含正确 `case_id`、契约全部字段；递归 Schema 校验通过。
7. 结果中每个簇 ID 与每个原始记录 ID 可追溯。
8. 没有补造文献、查询执行记录、人工复核或基准分数；不确定性如实列出。
9. 重复运行 `merge` 输出字节一致。
