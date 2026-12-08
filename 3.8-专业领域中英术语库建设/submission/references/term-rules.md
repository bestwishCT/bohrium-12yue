# 术语收录与维护规则

## 证据分级

| kind | 含义 | 能否支撑 collected |
|---|---|---|
| definition | 引文给出术语定义（"指/是/定义为"） | 能（引文须含中文或英文表达） |
| usage | 引文在实质语境中使用术语并体现概念边界 | 能（同上） |
| keyword_hit | 仅关键词出现，无定义或实质语境 | 不能，进 pending |

- 引文必须逐字来自来源卡，短而可回查；位置（页/段/句）与实际阅读范围必填。
- 关键词出现本身不构成定义；概念对应看内涵，不看词面。

## 收录字段

稳定 ID、zh、en、subfield、definition（简要含义）、usage_boundary（使用边界）、aliases、evidence_ids、status=collected。评审状态单独记录，不与收录状态混同。

## 待补证表

每条：id、zh/en（至少一个）、reason（具体缺口）、status：
- missing：材料未提供。
- unread：已有但未读取。
- access_failed：访问失败（全文未取得等）。
- concept_mismatch：概念确实不对应（须说明差异）。
不得把访问受限写成概念不对应；不得为凑数编造条目或引文。

## 归并

- 同一概念的不同词形（比表面积/比表面）归并到规范表达，别名入 aliases。
- 归并用 changes 记录：type=merge、term_id（被并条目）、merge_to（去向，须在新表）、justification。
- 不得静默删除；旧条目要么保留、要么进 pending、要么有合并记录。

## 维护（C03）

- 保留原始版本与稳定 ID；修改用 type=revise，before 逐字段等于旧表值，after 为新值，justification 说明依据。
- 新增用 type=add；转待补证用 type=remove_to_pending。
- 每条变更关联证据（如适用）；同一论文不同入口去重，不重复计数。
- 既有词库作资源：注明版本、来源、使用方式，区分已有/补证/新增。

## 诚实口径

- 离线建表不声称联网检索；外部搜集能力须另行公开验证。
- 结构检查通过不等于学术核验通过；概念判断留证据供人工复核。
- 数量目标达不到时如实报告差距。
