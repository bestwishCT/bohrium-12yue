---
name: academic-slides-generate-edit
description: Generate an academic presentation from a validated page plan and edit it through guarded, versioned local operations - exact-match text targeting, numeric fidelity against the paper, locked master/layout/theme protection, atomic edit batches with reason logs, per-slide diff and rollback. Use for 学术PPT生成与编辑、演示稿迭代、组会/开题/答辩/评审幻灯片修改、ppt-6ad93034, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json with an editable deck, evidence map and version records.
---

# 学术 PPT 生成与编辑

## 目标

把研究材料变成一版可打开、可编辑、可迭代的学术演示稿：页序规划有据、页面数字与论文一致、局部修改不改坏母版与其他页、每一轮改动可比对可回退。不做论文精读综述、不做可视化算法本身、不做写作润色、不做 PPT 软件开发。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际材料；以真实文件为事实依据，不按领域标签补造数据。
2. 生成与每次编辑后的页面数字都必须能在来源文本中找到原值；禁止按印象取整或编造。
3. 编辑只允许落在指定页的正文/标题/备注；母版、版式、主题、媒体是锁定元素，脚本拒绝任何指向它们的修改，并在写盘前断言其字节未变。
4. 每次编辑必须写 `reason`；`replace_text` 的 `old` 必须在该页恰好命中一个段落，防止改错页改错句。
5. 编辑批次是原子的：任一操作失败则整批不写盘。旧版本文件永不覆盖，回退就是使用旧文件。
6. `/app/output/result.json` 保留个案 `output_contract` 全部字段与正确 `case_id`；中间放 `/app/work`，尽早保存诚实部分结果。

## 执行流程

### 1. 准备来源与页计划

把论文真实文本整理为 `sources.json`（`sections/figures/tables`，图注明 `kind: data/schematic`）。按 [editing-rules.md](references/editing-rules.md) 写 `plan.json`：首页 title，必需角色页（默认 question/method/results/limitations，以案例为准）齐全，每页主张 ≤60 字、要点 ≤5 条且每条 ≤90 字、逐字证据、真实图表引用、不复制页面文字的备注；页数 ≤ `task.slide_limit`。

### 2. 生成 v1

```bash
python3 /skills/weekly-skill/scripts/deckedit.py generate --plan /app/work/plan.json --sources /app/work/sources.json --out /app/work/v1.pptx
```

先校验后写盘；任何错误整体拒绝。产物：`v1.pptx`（母版/版式/主题/备注齐备）、`v1.manifest.json`（版本 1、sha256、锁定部件清单）、`v1.evidence-map.json`。

### 3. 按指令局部编辑（每轮一个新版本）

把指令翻译为 `ops.json`（`{"ops":[...]}`），支持四种操作，均需 `slide`（1 起）与 `reason`：

- `replace_text`：`old`（该页逐字原文）→ `new`；用于压缩、扩写、换受众措辞。
- `set_bullets`：整页要点重写（密度与数字溯源仍受校验）。
- `retitle`：换页级主张。
- `set_notes`：换讲解备注（不得复制页面文字）。

```bash
python3 /skills/weekly-skill/scripts/deckedit.py edit --deck /app/work/v1.pptx --ops /app/work/ops1.json --sources /app/work/sources.json --out /app/work/v2.pptx --log /app/work/changes-v2.json
```

日志记录每个操作的 before/after、理由与输入输出 sha256。改坏了就回退：继续使用旧版本文件，或从旧版本重放同一 ops（确定性保证字节级一致）。

### 4. 逐页比对与交付版确认

```bash
python3 /skills/weekly-skill/scripts/deckedit.py diff --a /app/work/v1.pptx --b /app/work/v2.pptx --out /app/work/diff-v1-v2.json
```

diff 逐页列出增删改文本与备注变化，并单独报告母版/版式/主题/媒体是否被改动（应恒为空）。把最终交付版复制为 `/app/output/deck.pptx`，汇总各轮日志为版本记录。

### 5. 导出渲染

平台预装 `office-renderer`（见 `environment/resources.yaml`）；先探测实际命令（`command -v office-renderer soffice libreoffice`），典型回退：`soffice --headless --convert-to pdf --outdir /app/output /app/output/deck.pptx`。核对导出页数、字体、溢出后把工具与结果写入 `render`/`change_log`；工具不可用或失败时 `render.status: unavailable` 并在 `uncertainty` 如实声明，不伪造导出件。

### 6. 最终门禁

按契约写 `/app/output/result.json` 后运行：

```bash
python3 /skills/weekly-skill/scripts/deckedit.py check --deck /app/output/deck.pptx --plan /app/work/plan.json --sources /app/work/sources.json --result /app/output/result.json --baseline /app/work/v1.pptx
```

check 验证：页数与角色对计划无漏页、全部可见数字溯源、备注存在且不复制、密度合规、版式绑定完好、锁定部件与基线字节一致（即使绕过 edit 直接改 XML 也会被捕获）、result 契约递归通过、rendered 声明有真实文件。失败修根因重跑，不得放宽校验。

## 异常处理

| 情况 | 处理 |
|---|---|
| 材料为空/缺图/位图无法取数 | 诚实部分结果；图只能引用原图时标注，不凭空重绘 |
| old 文本不命中或多处命中 | 整批拒绝；先 diff/读页确认逐字原文再重试 |
| 指令要求改母版/页脚/主题 | 拒绝并说明锁定边界；如确需换模板走 9.3 类模板适配流程 |
| 页数超限/槽位不足 | 合并支撑细节页，保留必需角色；记录取舍 |
| 字体缺失/导出失败 | 记录回退与影响；render 诚实标 unavailable |
| 预算不足 | 保存最近已通过校验的版本与未完成清单，状态 partial |

## 适用范围与资源

适用于真实材料驱动的学术演示稿生成与多轮局部编辑；不声称覆盖任意美化需求或正式案例对照评分。

- Python 3.9+ 标准库，无网络；生成与编辑重复运行字节级一致。
- `scripts/deckedit.py`：generate / edit / diff / check。
- `scripts/pptxio.py`：确定性 OOXML 读写与段落级外科手术编辑。
- `scripts/slidecore.py`：溯源、密度、备注与递归契约校验。
- `references/editing-rules.md`：操作语义、锁定边界、版本与回退规则。
- `references/runtime-and-output.md`：路径、契约、渲染与自查。
- `references/minimal-example.md`：合成示意（明确标注，非正式答案）。
