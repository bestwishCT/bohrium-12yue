# 主线与页级规则

## 主线提取

1. 从摘要、引言末段与结论中识别：研究问题、核心做法、关键证据、边界与限制。
2. 区分主结论与支撑性细节：主结论各占一页；支撑细节合并或移入备注。
3. 页序按叙事组织：title → question → method → results（可多页）→ limitations → conclusion。`background/discussion` 可选。不按论文段落顺序搬运。
4. 必需角色以案例 `task.required_roles` 为准，默认 question/method/results/limitations；缺任一角色脚本拒绝。

## 页结构与密度

- 一页一个主张：`title` ≤60 字，是判断句而非栏目名（"500 次循环后保持率 92.3%" 优于 "实验结果"）。
- `bullets` ≤5 条、每条 ≤90 字；长段落改写为可讲述短语，完整表述放备注。
- 首页 role 必须是 `title`；首页之外每页都要有证据映射与备注。

## 证据与数字

- 每条 evidence：`source_id`（inventory 中真实 ID）+ `locator`（章节/图/表定位）+ `quote`（逐字子串，脚本做 `quote in source_text` 硬校验）。
- 页面（标题+要点）中出现的每个数字（含小数）必须能在该页引用来源的文本中找到原值。禁止按印象取整、换算单位后不注明、或把他人结果当本文结果。
- 首页数字允许来自论文任意来源（如标题中的年份）。

## 图表引用

- `figure_refs` 只能指向 inventory 中存在的图/表 ID；不存在即拒绝（防止讲到第三页引用不存在的图）。
- `use` 三值：`data`（实验数据图表）、`schematic`（机理/流程示意）、`illustration`（装饰性引用）。
- 来源 `kind: schematic` 的图只能以 schematic/illustration 引用；把示意图当实验数据展示会被拒绝。
- 生成页面上会保留图号、类型标签与图注首行，保证编号与正文引用对得上。

## 讲解备注

- 备注与页面文字分离生成：写过渡句、强调点、被问到时的补充证据定位。
- 少于 10 字、等于标题/要点拼接、或逐字包含全部要点的备注都会被拒绝。

## 模板与可编辑性

- 默认学术模板：16:9，Title/Content 两个版式，母版页脚"学术汇报 · 证据可追溯"，主题字体 Calibri/SimSun、主题色 1F4E79。案例给定模板时以案例为准并在结果中记录。
- 产物是真实 OOXML 包：母版、版式、主题、备注页齐备，任何一页都可在 PowerPoint/LibreOffice 中继续编辑。
