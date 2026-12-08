---
name: pdf-structure-parse
description: Parse a real research PDF into verbatim, page-locatable structure with deterministic multi-column reading order, running header/footer isolation, full block coverage, section/table/equation/figure assembly and an honest evidence gate. Use for 文献文档解析、PDF 解析、多栏阅读顺序、跨栏串栏修正、章节层级识别、表格结构还原、公式与特殊字符提取、扫描版 OCR 后校验, and tasks providing /input/case.json plus /input/task.md with an actual PDF and requiring /app/output/result.json.
---

# 文献文档解析：逐字提取 + 阅读顺序 + 结构还原 + 证据门禁

## 目标与边界

把运行时提供的真实 PDF 解析成可复核的结构化结果：正文按原版面顺序、页眉页脚隔离、章节层级、表格/公式/图注带页码与块定位。只做结构解析，不解释图表科学含义；不预置任何提取答案层，一切文本来自对实际 PDF 的运行时提取。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md` 与 `environment/resources.yaml`，再读实际 PDF。当前案例的 `output_contract` 优先于本 Skill 的通用结构。
2. 所有输出文本必须逐字来自工具提取或 OCR 结果；读不出的部分写入 `unreadable`，不得猜测补齐。
3. `blocks.json` 中每个正文块必须被 structure 恰好认领一次（全量覆盖），页眉页脚单独隔离保留。
4. `/app/output/result.json` 必须含正确 `case_id` 与原 `output_contract` 全部字段；中间文件放 `/app/work`。尽早保存诚实的部分结果。
5. 状态只能是 `complete/partial/insufficient_evidence/failed`；有 unreadable、degraded 或失败区域时不得标 complete。

## 工具调用与失败回退

预装工具的实际路径与参数以 `environment/resources.yaml` 声明为准（pinned 镜像）：

- `pdf-text-tool`：首选。对真实 PDF 提取带边界框的行级文本，转成 [lines-format.md](references/lines-format.md) 的 `/app/work/lines.json`。
- 回退 1：工具无边界框输出 → `degraded: true`，按自然顺序手工组织 blocks（bbox 为 null），最终只能 partial，并声明"顺序未机器验证"。
- 回退 2：无文字层扫描件 → `pdf-render-tool` 渲染 + `ocr-tool` 识别，输出同样带行框；低置信区域进 `unreadable`。
- 回退 3：加密、损坏或工具缺失 → 记录真实错误，状态 failed/partial，不伪造内容。

## 执行流程

### 1. 提取行级文本

按上节生成 `/app/work/lines.json`。逐字保留行文本，统一坐标系（左上原点，y 向下）。

### 2. 重建阅读顺序

```bash
python3 /skills/weekly-skill/scripts/pdfparse.py order --lines /app/work/lines.json --out /app/work/blocks.json
```

脚本（Python 3.9+ 标准库，无网络）执行：页眉页脚检测隔离 → 通栏分带 → 双栏检测（左栏先于右栏）→ 段落切块 → caption/heading/reference 初标。算法细节见 [structure-and-checks.md](references/structure-and-checks.md)。bbox 越界、退化、页码重复等坏输入会被拒绝：修输入，不绕过。

### 3. 先写部分结果

按当前案例 `output_contract` 创建 `/app/output/result.json` 骨架：正确 `case_id`、partial 状态、已有字段与"结构组装中"的限制说明。

### 4. 人工组装结构

对照渲染页面（可用 `pdf-render-tool` 出图核对版面）把 blocks 组装为 `/app/work/structure.json`：

- sections：标题、层级、heading 块与成员块；修正启发式误标。
- tables：编号、页码、构成块；跨页续表分别登记并注明续接关系。
- equations：编号（原文无编号则 null）、页码、块、LaTeX 转录；上下标/希腊字母逐符号对照原图，读不出进 unreadable。
- figures：编号、页码、题注块与逐字题注引文。
- unreadable：页码、区域、真实原因。

把案例 `output_contract` 原样复制到 `blocks.json` 顶层 `output_contract` 字段。

### 5. 门禁校验

```bash
python3 /skills/weekly-skill/scripts/pdfparse.py check --blocks /app/work/blocks.json --structure /app/work/structure.json --result /app/output/result.json
```

拒绝：漏块/重复认领/未知块、题注引文不逐字、页码不一致、公式缺 LaTeX、unreadable 却标 complete、契约字段缺失。修复真实问题后重跑，直到 `checked`（warnings 需人工确认并记录）。

### 6. 映射到输出契约

把 structure 与 blocks 映射进 `result.json`：解析结果（章节树、正文顺序文本、表格、公式、图注）、每项的页码+block_id+bbox 定位、被隔离的页眉页脚清单、unreadable 与不确定性、运行状态与真实修改记录。契约字段名以案例为准；额外审计可另存 `/app/output/parse-audit.json`（确认契约允许）。

## 异常处理

| 情况 | 处理 |
|---|---|
| 空 PDF / 0 页 | 合法空结构 + 诚实状态，不制造内容 |
| 多栏误判 | 人工修正 structure 归属并记录；不改原始提取 |
| 表格为图片 | 渲染后 OCR 或人工转录，标注来源方式；失败进 unreadable |
| 公式符号歧义 | 保留原文字符对照，LaTeX 存疑处注明，不强行定稿 |
| 页码错乱 | 用物理页序并记录与印刷页码的差异 |
| 预算不足 | 保留已校验部分块与未完成清单，状态 partial |

## 资源

- `scripts/pdfparse.py`：order / check 两个子命令，确定性、标准库。
- `references/lines-format.md`：输入格式、工具调用与回退。
- `references/structure-and-checks.md`：结构 schema、校验规则、顺序算法。
- `references/minimal-example.md`：合成最小示例（明确标注非正式答案）。
