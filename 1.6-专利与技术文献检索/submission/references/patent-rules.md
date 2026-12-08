# 专利检索规则：号码、族、状态、授权与风险

本文件定义 `scripts/patents.py` 实际执行的规则。规则与脚本不一致时以脚本为准并修复文档。

## 1. 号码规范化与角色

- 输入大写化，去空格/逗号/句点/连字符；WO 公开号保留 `WOYYYY/NNNNNN` 识别后合并为 `WOYYYYNNNNNN`。
- 公开/授权形态：`CC + 数字 + 可选 kind code`。角色由 kind code 首字母决定：A=publication，B=grant，U=utility_model；无 kind 且无声明 → role unknown（标记）。
- 申请/优先权形态：`CC + 系列号/流水号`（如 US16/123456），保留斜杠结构；声明 number_type=application/priority 时按此解析。
- 声明角色与 kind code 矛盾（如声明 grant 但 kind=A1）→ 标记 issue。
- 各国数字长度验证表：US 7–11、EP 7–8、WO 8–10、CN 9–12、JP 6–10、KR 7–10、DE 9–11、GB 7–8、FR 7–8。表外国家 → "unverified" issue。长度越界 → issue。
- 所有 issue 进入 number_validation 与风险旗标；异常号码不被静默接受，也不被静默丢弃。

## 2. IPC/CPC 规范化

去空格大写后匹配 `-section(字母数字) 主组/ subgroup` 模式（如 H01M 10/052）；不匹配 → 保留清洗串并标记 info 旗标。

## 3. 同族归并

- 每件专利必须属于恰好一个族，或显式 standalone（附理由）。
- `basis=shared_priority`：脚本机械验证全体成员的规范化优先权号集合交集非空。
- `basis=declared_equivalent` 或 `manual`：必须写 notes 并附成员记录原始 JSON 中的逐字证据。
- `scope` 必须声明 simple 或 extended；extended 必须写明扩展判据。观察到的链接不等于穷尽同族——报告固定携带该不确定性。

## 4. 法律状态

- 每件专利一条；status ∈ granted/pending/withdrawn/rejected/expired/unknown。
- 非 unknown：必须附该记录 `legal_status` 字段文本中的逐字 quote；记录无状态文本 → 拒绝（防伪造）。
- `query_date` 必填、YYYY-MM-DD、不得晚于 as_of；`staleness_days = as_of - query_date` 由脚本计算，>30 天自动 warning。
- 强度：`official_record` 仅限绿源；`secondary_aggregator` 自动 warning（非官方登记）；`unverified` 强制 status=unknown。
- 红源专利：status 只能 unknown（受限许可下不得以受限文本 substantiate 状态）。
- unknown 必须写 note 说明缺什么。状态是查询日快照，不是当前官方状态——报告固定携带该不确定性。

## 5. 授权分级（绿/黄/红）

| 分级 | 规则 |
|---|---|
| green | 可逐字引用，标注来源与查询日期 |
| yellow | 可引用但每条证据必须带 attribution=来源名 |
| red | 任何逐字引用都拒绝；只能 `{record_id, display:"restricted_existence_only"}` 列出；authorization 必须写降级方案；自动 critical 旗标 |

- authorization 必须覆盖全部输入来源，tier 与声明一致，permitted_use 非空。
- 不绕过付费墙、不上传受限数据、不展示受限原文。

## 6. 权利要求与主题证据

- claim_annotations：claim_id 必须真实存在于该专利；quote 在该权利要求文本中逐字出现；summary 非空且不得超出引文支持的范围（人工复核点）。
- topic_findings：expression 非空；query_id 若给出必须真实；matched 指针必须存在于专利或技术文献；逐字证据按授权分级校验。

## 7. 风险旗标与确定性

- 脚本自动计算：号码 issue（warning）、分类号异常（info）、二手状态（warning）、过期状态（warning）、unknown 状态（info）、红源（critical）；人工旗标带 origin=manual 保留。
- 族按 family_id、standalone 按 record_id、状态按 record_id、授权按来源名排序；相同输入重复运行字节一致；`check` 全量重算比对。
