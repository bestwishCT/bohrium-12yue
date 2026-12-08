# 运行时路径与输出核验清单

## 路径约定

| 路径 | 用途 |
|---|---|
| `/input/case.json`、`/input/task.md` | 案例标识、taxonomy、命名模板、文档集合、output_contract |
| `/app/work/classify/` | inventory.json、decisions.json、plan.json、log.json |
| `/app/output/result.json` | 最终结果（case_id + 原 output_contract 全部字段） |
| 整理后目录 | 任务指定；未指定时用 `/app/output/organized/` 并在结果中声明 |

## result.json 必含语义

- 正确 `case_id`；诚实 `status`（apply 日志有 failed 时不得 complete）。
- 全量文档清单：doc_id、类别、目标路径、标签、逐字证据、归属依据（rationale）、重复/版本处置与 canonical 指向、缺失字段。
- 命名与冲突：实际模板、NA 降级明细、collision 处理记录。
- 操作证据：计划哈希、日志位置或内容、rollback 映射，使他人可复跑与回退。
- 失败与恢复：failed 明细、真实原因、恢复方式。
- 不确定性与限制：未确认的身份组、无文本层材料、快照边界。

## 交付前自查

1. `documents_verified=true`，inventory 与原始文档集合逐条一致（数量、ID、来源路径）。
2. `organize` 退出码 0；plan.summary.planned_count == document_count；目标路径唯一。
3. `apply` 后 log.summary.failed == 0（或结果如实 partial 并列明失败项）。
4. `check` 退出码 0；警告逐条人工补核并记录。
5. 结果中每个 doc_id 可追溯；逐条类别/目标/去重结论与计划一致；证据为逐字引文（生成文件名不算证据）。
6. 契约字段名、类型、枚举、嵌套与原 output_contract 一致。
7. 不宣称未做之事：未读全文不引全文，未执行回滚不声称已回滚，不虚构基准分数。
