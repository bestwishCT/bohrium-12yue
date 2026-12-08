---
name: academic-template-fit
description: Apply a real master/layout/theme pptx template to an entire academic deck with auditable inheritance - verbatim template parts, per-slide layout binding, locked footer/logo protection, readable font ladder against fixed placeholder boxes, aspect-preserving figure fit, full-deck batch coverage and byte-level consistency checks. Use for 学术PPT模板与格式适配、模板套用、版式约束、批量一致性、ppt-710fbc72, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json with an adapted editable pptx, fit report and render records.
---

# 学术 PPT 模板与格式适配

## 目标

把源论文内容与起始演示稿真正套进指定模板：母版/版式/占位符继承关系可查、锁定元素（页脚/Logo/主题）不被改动、整册每一页都完成适配、文本在固定版心内可读不溢出、图表等比缩放、导出结果可复核。不做论文精读、不做绘图算法、不做写作润色。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再读实际模板与起始 deck；以真实文件为事实依据。
2. 模板的母版、版式、主题、notes 母版必须逐字节保留（真实继承）；任何改写、注入外来版式都会被审计拒绝。
3. 母版上的非占位符形状（页脚、Logo 等）是锁定元素：不得在页面级覆盖，spec 不得要求修改。
4. 批量一致性：spec 必须覆盖起始 deck 的每一页；只修封面和前三页会被拒绝。
5. 文本溢出时沿字号阶梯降到仍可读的档位（≥min_font，默认 14pt）；最低档仍放不下就拒绝该页写法并建议拆页，禁止压到不可读硬塞。
6. 图表按容器等比缩放（长宽比误差 ≤1%），不得拉伸；页面数字必须能在来源中原值找到。
7. `/app/output/result.json` 保留个案 `output_contract` 全部字段与正确 `case_id`；中间放 `/app/work`，尽早保存诚实部分结果。

## 执行流程

### 1. 解析模板

```bash
python3 /skills/weekly-skill/scripts/templatefit.py inspect --template /input/template.pptx --out /app/work/template-report.json
```

报告版式清单、占位符类型/几何/字号、主题字体与主题色、锁定形状名。模板只有文本规范（JSON）时先用 `maketemplate --spec template.json --out template.pptx` 生成真实模板包（示例规范见 [example-template.json](references/example-template.json)，合成示意）。确认版式足以承载页类型；占位符缺失时记录替代方案（如用 Content 版式承载），不得伪造继承。

### 2. 写适配 spec

按 [template-rules.md](references/template-rules.md) 写 `spec.json`：`case_id`、`layout_map`（角色→版式名）、`font_ladder`/`min_font`、逐页 `content`（slide 序号、≤60 字标题、≤5 条且每条 ≤90 字要点、≥10 字备注、可选 `figure:{media,x,y,cx,cy}` 容器）。内容取自真实论文；提供 `sources.json` 时数字溯源强制生效。每页都必须有条目。

### 3. 整册套用

```bash
python3 /skills/weekly-skill/scripts/templatefit.py fit --deck /input/start.pptx --template /input/template.pptx --spec /app/work/spec.json --out /app/work/adapted.pptx --report /app/work/fit-report.json --sources /app/work/sources.json
```

fit 逐字节复制模板结构部件，重绑每页版式，把标题/要点写入占位符几何，按阶梯选可读字号，图表读 PNG 原生尺寸后等比放入容器，保留备注，移除起始稿中的锁定元素覆盖并记录。任何校验失败整体拒绝。`fit-report.json` 记录每页版式/字号/溢出状态/图表长宽比误差、模板部件 sha256 与移除的覆盖。

### 4. 导出渲染

平台预装 `office-renderer`（见 `environment/resources.yaml`）；先探测实际命令（`command -v office-renderer soffice libreoffice`），典型回退：`soffice --headless --convert-to pdf --outdir /app/output /app/work/adapted.pptx`。逐页核对导出与 pptx 一致：字体未替换（可用 font-discovery）、页脚/页码齐全、图片未丢未裁、备注未错位；把工具、命令与偏差写入渲染记录。工具不可用或失败时 `render.status: unavailable` 并在 `uncertainty` 如实声明，不伪造导出件。

### 5. 独立审计与交付

把 `adapted.pptx`、`fit-report.json` 与导出件复制到 `/app/output`，按契约写 `result.json`，然后：

```bash
python3 /skills/weekly-skill/scripts/templatefit.py check --pptx /app/output/adapted.pptx --template /input/template.pptx --spec /app/work/spec.json --result /app/output/result.json --sources /app/work/sources.json
```

check 审计：模板部件逐字节一致且无外来部件、每页绑定模板版式、锁定元素无页面级覆盖、标题/要点/备注与 spec 一致、字号在阶梯内且标题>正文、固定版心无溢出、图表长宽比与容器合规、数字溯源、result 契约递归通过、rendered 声明有真实文件。失败修根因重跑。

## 异常处理

| 情况 | 处理 |
|---|---|
| 模板缺版式/占位符 | inspect 如实报告；用兼容版式替代并记录，不伪造继承 |
| 标题过长/正文溢出 | 先改写压缩；最低可读档仍放不下则拒绝并拆页，不压字号硬塞 |
| 字体缺失 | 记录主题字体与实际回退（font-discovery），声明导出风险 |
| 图表源失效/非 PNG | 拒绝该 figure 条目并说明；保留原图引用时标注限制 |
| 起始稿含锁定覆盖 | fit 自动移除并记录；spec 主动要求修改则拒绝 |
| 导出失败/预算不足 | 保留 pptx 与 fit-report，状态 partial，写明未完成部分 |

## 适用范围与资源

适用于"论文内容 + 真实模板 → 整册适配 pptx + 导出复核"；当前图表适配支持 PNG 位图（原生尺寸从 IHDR 读取），其他格式如实报限制。不声称覆盖任意艺术排版。

- Python 3.9+ 标准库，无网络；重复运行字节级一致。
- `scripts/templatefit.py`：maketemplate / inspect / fit / check。
- `scripts/pptxio.py`：确定性 OOXML 读写；`scripts/slidecore.py`：溯源与契约校验。
- `references/template-rules.md`：继承、锁定、字号阶梯、图表与批量规则。
- `references/runtime-and-output.md`：路径、契约、渲染与自查。
- `references/example-template.json`：可复用模板文本规范（合成示意）。
- `references/minimal-example.md`：最小调用示例（合成示意，非正式答案）。
