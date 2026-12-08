# 运行时路径与输出核验清单

## 路径约定

| 路径 | 用途 |
|---|---|
| `/input/case.json`、`/input/task.md` | 原始输入：案例标识、任务规则、材料位置、output_contract |
| `/app/work/library/` | inventory.json、plan.json、log.json、manifest.json 等中间文件 |
| `/app/output/result.json` | 最终结构化结果（case_id + 原 output_contract 全部字段） |
| 资料库目录 | 由任务指定；未指定时用 `/app/output/library/` 并在结果中声明 |

## result.json 必含语义

- 正确 `case_id`；诚实 `status`（有 failed 条目时不得 complete）。
- 全量文件清单：每个输入文件的 file_id、原相对路径、sha256、处置（ingest/duplicate/skip）、目标路径或跳过原因。
- 元数据清单：字段值 + source + evidence；缺失字段显式 missing。
- 重复组与版本链：canonical 指向、version_of、version_note。
- 操作证据：日志与清单的位置（或内容），使他人可复跑 verify。
- 失败与恢复：failed/skipped 明细、原因、恢复方式。
- 不确定性与限制：启发式版本候选未确认、无权限范围、快照边界。

## 交付前自查

1. `scan_verified=true` 且 inventory 与实际目录逐条一致（含 walk_errors）。
2. `apply` 退出码 0；log.summary.logged_count == inventory.file_count。
3. `verify` 对资料库退出码 0（missing/hash_mismatch 为空）。
4. `check` 退出码 0；有警告时逐条人工补核并记录。
5. 结果中每个输入文件可追溯（file_id 或原路径出现在结果里）。
6. 契约字段名、类型、枚举、嵌套与原 output_contract 一致；附加审计字段放契约允许的位置或附属文件。
7. 不宣称做过未做的事：未读的内容不引用，未执行的恢复不声称完成，不虚构基准分数。
