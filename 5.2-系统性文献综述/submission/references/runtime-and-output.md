# 运行与输出契约

## 路径与事实边界

- 只从 `/input/case.json`、`/input/task.md` 及真实关联材料读取；不假设学科、库名或论文内容。
- 中间文件（inventory/protocol/screening/quality/synthesis 与各审计）放 `/app/work`；最终结果放 `/app/output`。
- `/app/output/result.json` 含正确 `case_id` 与原 `output_contract` 全部字段；类型、枚举、嵌套以当前输入为准。审计 JSON 是中间件，须忠实映射而非盲目改名。

## 标准结果结构（契约未另行规定时）

```
case_id, status, protocol_version, protocol_hash,
flow{identified, round1_excluded, round2_excluded, pending, included},
screening_records[]（全量，两轮决定与条款/引文/理由）,
included_records[], pending_records[], excluded_records[],
quality_assessments[]（逐维分数、证据、等级、note）,
claims[]（finding/conflict/gap，内嵌逐字 evidence）,
scope_statement, uncertainty[]
```

## 状态与异常

- 空来源：合法空流程、零计数与"未提供来源"说明；不虚构文献。
- 全文不可得：待定 + gap；不声称读过未访问全文。
- 检索为空或接口异常：记录真实状态；未执行的库保持 `executed:false`。
- 方案修订：换版本号并重筛或记录正式修正；哈希不一致会被拒绝。
- 部分完成：用契约允许的状态并列出未完成项；终检不会把 partial 标为通过。
- 自动提取不等于全集确认：核对路径、ID、总数后才设 `sources_verified=true`。

## 提交前自查

1. 每个来源两轮都有去向；排除有排除条款 + 逐字引文 + 理由。
2. 纳入集只含全文可得且满足纳入条款者；待定有具体 gap。
3. 质量评价覆盖全部纳入研究；等级等于按规则计算值；分数在量表范围内。
4. 每条论断回链纳入证据的逐字原文；冲突双方并列；空白有限定范围。
5. flow 与筛选记录重算一致；protocol_hash 全程一致。
6. 无绝对化断言、无凭据、无虚构基准分数、无预制正式答案。
7. 运行 `check --inventory ... --screening ... --quality ... --review ... --result ...`；非标准契约警告须人工补核。
