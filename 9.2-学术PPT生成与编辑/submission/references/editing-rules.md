# 编辑与版本规则

## 页计划（生成前）

- 首页 `role: title`；必需角色默认 question/method/results/limitations（以案例 `task.required_roles` 为准）。
- 每页一个主张（≤60 字），要点 ≤5 条、每条 ≤90 字；内容页必须有逐字证据与 ≥10 字备注。
- 证据 `quote` 必须是来源文本的逐字子串；页面数字必须能在来源中找到原值。
- `figure_refs` 只指向真实图表；`kind: schematic` 的图不得以 `use: data` 引用。

## 四种编辑操作

| 操作 | 参数 | 硬校验 |
|---|---|---|
| `replace_text` | slide, old, new, reason | old 在该页恰好命中 1 个段落；new 非空、长度合规（标题 60/正文 90）、数字溯源 |
| `set_bullets` | slide, bullets, reason | 1..5 条、每条 ≤90 字、数字溯源、备注不得因此变成复制 |
| `retitle` | slide, new, reason | 非空 ≤60 字、数字溯源 |
| `set_notes` | slide, text, reason | ≥10 字、不等于标题/要点拼接、不逐字包含全部要点；标题页无备注部件时拒绝 |

通用：`reason` 必填；`slide` 必须是 1..N 的整数；`target` 为 master/layout/theme/media 或 slide 传字符串一律拒绝。

## 锁定边界

- 母版、版式、主题、notes 母版、媒体文件在编辑中字节不变；写盘前脚本断言，check 用基线再验。
- 页面上名为 Footer/Logo 的形状视为锁定元素，拒绝替换或覆盖。
- 换模板、改页脚属于模板适配任务，不在本 Skill 编辑范围内；如实告知而不是硬改。

## 原子性与版本

- 一批 ops 顺序校验+应用；任一失败整批不写盘，不产生半成品版本。
- 每轮编辑输出新文件（v1→v2→…），旧文件永不覆盖；日志含 before/after、reason、输入输出 sha256。
- 回退 = 使用旧版本文件；从同一旧版本重放同一 ops 必得字节级相同结果（确定性）。
- 交付版在 result/change_log 中明确指认；diff 报告母版/媒体变化应恒为空。

## 受众与语言改写

- 换受众（导师/评审/同行）通过 replace_text/set_bullets 落地：术语、符号、数值与论文保持一致，只改表述粒度与强调点。
- 换语言时数字与单位原样保留；译名首次出现括注原文，禁止顺手取整。
