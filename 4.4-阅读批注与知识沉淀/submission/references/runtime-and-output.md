# 运行时路径与输出核验清单

## 路径约定

| 路径 | 用途 |
|---|---|
| `/input/case.json`、`/input/task.md` | 案例标识、批注来源与材料位置、output_contract |
| `/app/work/notes/` | inventory.json、notes.json、store.json 等中间文件 |
| `/app/output/result.json` | 最终结果（case_id + 原 output_contract 全部字段） |

## result.json 必含语义

- 正确 `case_id`；诚实 `status`。
- 全量批注清单：annotation_id、文件（含归并后的规范副本与 original_file）、页码、类型、颜色、逐字引文、锚点状态；invalid 批注及真实原因。
- 笔记条目：note_id、kind、claim、逐字证据、来源坐标（文件/页/类型）。
- 关联：两端 note_id、实体、两端逐字依据。
- 搁置清单：annotation_id + 原因（锚点错位、疑似编造、无权限、版本冲突等）。
- 检索验证：实际执行过的查询与命中笔记；召回不足的处理说明。
- 警告与不确定性：跨版本候选组、无权限范围、语义支撑需人工复核项。

## 交付前自查

1. `extract_verified=true`；valid+invalid 总数 == 输入批注数；归并副本的 original_file 正确。
2. `build` 退出码 0；每条批注被笔记引用或 parked；每条笔记有逐字证据；每条关联两端实体逐字可查。
3. `search` 用任务实际问题验证过沉淀条目可检索；topk>0。
4. `check` 退出码 0；警告逐条人工补核并记录。
5. 结果中每个 annotation_id 与 note_id 可追溯；kind/claim 与 store 一致；结果保留逐字支撑片段。
6. 契约字段名、类型、枚举、嵌套与原 output_contract 一致。
7. 语义复核（机器无法证明的部分）：claim 是否真的被其 evidence 支撑；关联是否有研究价值而不只是字面共享。
8. 不宣称未做之事：未核对的锚点不声称 verified，未裁定的版本不声称已归并，不虚构基准分数。
