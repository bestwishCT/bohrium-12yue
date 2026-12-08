---
name: paper-to-academic-slides
description: Convert a research paper into an editable academic presentation with a defensible storyline, per-slide claims, verbatim evidence mapping to sections/figures/tables, numeric fidelity checks, speaker notes and a deterministic stdlib-built pptx. Use for 论文转学术PPT、学术汇报、paper-to-slides、组会/答辩/评审演示、ppt-c7b80f0d, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json with an editable deck, page-level evidence map and render/version records.
---

# 论文转学术 PPT

## 目标

把一篇论文重写为页级离散表达：一页一个主张，主张挂接论文中真实存在的图、表或段落，数字与单位逐字可回溯，在模板约束内生成可编辑、可放映、可复核的 pptx。不做论文精读结论生成、不做科研绘图美化、不做写作润色。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际论文材料（PDF 用预装 pdf-text-tool 提取真实文本）。不得依据案例标签或领域印象补造内容。
2. 页面上的每个数字都必须出现在该页引用的来源文本中；每条证据 `quote` 必须在对应来源中逐字出现。脚本会拒绝编造、取整或张冠李戴。
3. 示意图（`kind: schematic`）只能以 `use: schematic/illustration` 引用，不得当实验数据展示。
4. 主线必需页（默认 question/method/results/limitations，以案例 `task.required_roles` 为准）缺一不可；页数不得超过 `task.slide_limit`。
5. `/app/output/result.json` 必须含正确 `case_id` 和原 `output_contract` 全部字段；本 Skill 默认结构不得覆盖个案契约。
6. 中间文件放 `/app/work`，最终产物放 `/app/output`。尽早保存诚实的部分结果，再增量完善；部分结果不得标记 complete。

## 执行流程

### 1. 盘点来源

```bash
python3 /skills/weekly-skill/scripts/paper2ppt.py extract --case /input/case.json --out /app/work/ppt
```

生成 `inventory.json`（章节/图/表全集、定位、任务约束）与 `outline.template.json`（占位骨架，不是答案）。逐项核对 `source_index` 是否覆盖论文全部章节与图表；论文以 PDF 提供时，先把真实提取文本按同结构写入 `case.json` 的 `paper` 字段或手工建立等价 `inventory.json`，不得修改原输入来迁就脚本。材料为空时状态为 `empty_source`：按契约输出诚实部分结果，不编造论文。

### 2. 提取主线并填写页级大纲

阅读 [storyline-rules.md](references/storyline-rules.md)。将模板复制为 `/app/work/ppt/outline.json`，逐页替换：

- 首页 `role: title`；其余每页一个 `role` 与一句 ≤60 字的主张 `title`。
- `bullets` ≤5 条、每条 ≤90 字，是改写后的可讲述短语，不是段落搬运。
- 每个内容页至少一条 `evidence: {source_id, locator, quote}`；`quote` 逐字摘自该来源。
- `figure_refs: {id, use}` 只能指向 inventory 中真实图表；数据页引数据图，示意图明确标注。
- `notes` 写过渡、强调点与被追问时的补充证据，不得复制页面文字。
- 页序按叙事主线（问题→方法→证据→限制→结论）组织，不按论文段落顺序。

### 3. 机械校验并生成可编辑 pptx

```bash
python3 /skills/weekly-skill/scripts/paper2ppt.py build --inventory /app/work/ppt/inventory.json --outline /app/work/ppt/outline.json --out /app/work/ppt/deck.pptx
```

脚本先校验（必需角色、逐字引文、图表存在性、示意图用法、数字溯源、密度、备注防重复、页数上限），全部通过才写盘；任何错误都整体拒绝，修大纲而不是绕校验。产物：`deck.pptx`（母版/版式/主题齐备、逐页可编辑、含备注页）、`deck.evidence-map.json`（页级证据映射）、`deck.build-report.json`（检查项与 sha256）。

### 4. 导出渲染与版本记录

平台预装 `office-renderer`（见 `environment/resources.yaml`）。先探测实际可用命令再调用，例如：

```bash
command -v office-renderer soffice libreoffice
# 典型调用（以实际探测到的工具为准）：
soffice --headless --convert-to pdf --outdir /app/output /app/work/ppt/deck.pptx
```

导出成功后抽查 PDF 页数与 pptx 一致、字体未被替换、文字未溢出，把工具名、命令与结果写入 `render` 与 `change_log`。渲染工具不可用或导出失败时：保留 pptx 源文件，`render.status` 写 `unavailable`，在 `uncertainty` 中如实声明未验证渲染，不得伪造 PDF/PNG 或软件状态。可用 `font-discovery` 核对目标字体缺失情况并记录回退。

### 5. 映射输出契约

把最终 `deck.pptx`、`deck.evidence-map.json` 与导出件复制到 `/app/output`，按当前案例 `output_contract` 写 `result.json`：正确 `case_id`、状态、演示文件与证据映射路径、`slide_count`、渲染记录、来源定位、不确定性与变更记录。契约未指定时默认字段见 [runtime-and-output.md](references/runtime-and-output.md)。

### 6. 独立复核

```bash
python3 /skills/weekly-skill/scripts/paper2ppt.py check --pptx /app/output/deck.pptx --inventory /app/work/ppt/inventory.json --outline /app/work/ppt/outline.json --result /app/output/result.json
```

`check` 解包 pptx 逐页断言：页数/角色/标题/要点/备注与大纲一致（交付件未被改坏）、版式绑定与母版存在、证据映射逐页覆盖且引文逐字、`result.json` 递归满足契约、`rendered` 声明必须有真实导出文件。失败就修根因后重跑，不得把拒绝解释为通过。

## 异常处理

| 情况 | 处理 |
|---|---|
| 论文材料为空/加密无法提取 | `empty_source` 或部分结果，写明缺失与影响，不编造内容 |
| 图表无法提取、公式为图片 | 以图注与编号引用原图，标注 `use` 与限制；不凭空重绘数据 |
| 数字在来源中找不到 | 拒绝该页写法；回论文核对原值与单位，或删去该主张 |
| 页数超限 | 合并支撑性细节页，保留必需角色页；不得静默删限制页 |
| 模板占位符不足/字体缺失 | 记录实际回退与版面影响；渲染不可用时诚实声明 |
| 预算不足 | 保存已通过校验的部分产物与未完成清单，状态 partial |

## 适用范围与资源

适用于有真实论文/材料输入的学术汇报转换；不声称替代人工学术判断或正式案例对照评分。

- Python 3.9+ 标准库，无网络、无第三方依赖；重复运行字节级一致。
- `scripts/paper2ppt.py`：extract / build / check 三个子命令。
- `scripts/pptxio.py`：确定性 OOXML pptx 读写（zipfile+XML）。
- `scripts/slidecore.py`：来源溯源、大纲校验、递归契约检查。
- `references/storyline-rules.md`：主线、页结构、证据与备注规则。
- `references/runtime-and-output.md`：路径、契约、渲染与自查清单。
- `references/minimal-example.md`：明确标注为合成示意的最小输入输出。
