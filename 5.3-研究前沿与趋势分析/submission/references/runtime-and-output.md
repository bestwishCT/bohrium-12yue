# 运行与输出契约

## 路径与事实边界

- 只从 `/input/case.json`、`/input/task.md` 及真实关联材料读取；不假设学科、年份或论文内容。
- 中间文件（inventory/analysis/audit）放 `/app/work`；最终结果放 `/app/output`。
- `/app/output/result.json` 含正确 `case_id` 与原 `output_contract` 全部字段；类型、枚举、嵌套以当前输入为准。`audit.json` 是中间件，须忠实映射。

## 标准结果结构（契约未另行规定时）

```
case_id, status, scope_statement,
stats{source_count, dated_count, undated_source_ids, yearly, year_basis_counts,
      windows[], growth[], topic_yearly, window_size},
topics[], assignments[], phases[], representatives[],
phases_without_representative[], claims[], uncertainty[]
```

- `stats` 必须与脚本重算完全一致；结果中篡改统计会被终检拒绝。
- 每条论断内嵌逐字证据；趋势论断的统计值须与重算一致。

## 状态与异常

- 空来源：合法空统计（yearly/windows 为空）与空论断；不虚构趋势。
- 年份缺失：单列 undated；不进入年度统计，不作阶段代表作。
- 口径混杂：记录 year_basis 并在结论说明影响。
- 部分完成：用契约允许状态并列出未完成项；终检不把 partial 标为通过。
- 自动提取不等于全集确认：核对路径、ID、总数后才设 `sources_verified=true`。

## 提交前自查

1. 每个来源有主题归属或理由；无年份来源单列。
2. 趋势由重算统计支撑，文中数字与统计一致；演化跨来源跨年份。
3. 阶段无重叠无缺口覆盖观测年份；代表作覆盖各阶段、口径可说明、非纯被引。
4. 空白有排除依据与逐字证据，不是检索遗漏。
5. 每条论断回链逐字原文；无绝对化断言、无凭据、无虚构基准分数。
6. 运行 `check --inventory ... --audit ... --result ...`；非标准契约警告须人工补核。
