# 运行时路径与输出核验清单

## 路径约定

| 路径 | 用途 |
|---|---|
| `/input/case.json`、`/input/task.md` | 案例标识、问题清单、知识库位置、output_contract |
| `/app/work/kbqa/` | index.json、answers.json 等中间文件 |
| `/app/output/result.json` | 最终结果（case_id + 原 output_contract 全部字段） |

## result.json 必含语义

- 正确 `case_id`；诚实 `status`。
- 逐问回答：question_id、status、answer、claims+citations（file、chunk_id、quote，与已验证证据完全一致）、missing、conflict_notes。
- 证据回链坐标：段落序号与行号区间、文件 sha256（可另附索引摘要或附属文件，若契约允许）。
- 检索范围声明：实际根目录、排除的重复副本、不可读文件与 walk 错误。
- 失败与恢复：索引后库变动的重建记录、未答问题及原因。
- 不确定性与限制：版本候选未裁定、证据语义支撑需人工复核的部分。

## 交付前自查

1. `index_verified=true`，索引文件数/chunk 数与实际目录一致。
2. `verify` 退出码 0（全部引用五重校验通过，问题全覆盖）。
3. `check` 退出码 0；警告逐条人工补核并记录。
4. 结果中每个 question_id 可追溯；逐问状态与 answers 一致；结果内引用与已验证证据逐条一致。
5. insufficient 问题在结果中没有编造论断；conflicting 问题保留双方证据。
6. 契约字段名、类型、枚举、嵌套与原 output_contract 一致。
7. 语义复核（机器无法证明的部分）：每条 quote 是否真的支撑对应 claim；不相关但逐字的引用要人工剔除。
8. 不宣称未做之事：未读的文件不引用，未裁定的冲突不声称已裁定，不虚构基准分数。
