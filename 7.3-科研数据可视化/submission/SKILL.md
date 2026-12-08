---
name: research-svg-figures
description: Render scientific figures as deterministic text SVG from research tables with chart-type planning, zero-baseline bars, explicit units, error-bar definitions, colorblind-safe palette and a numeric sidecar; a check gate re-renders from data and rejects any mismatch between figure geometry, sidecar values and source data. Use for 科研数据可视化、图表选择、SVG 绘图、柱状图/散点图/折线图/直方图、误差线与图注、图表与数据一致性校验, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 科研数据可视化（图数一致性门禁）

## 目标与边界

把科研表格变成可复核的图件：图型选择有依据、每个视觉元素与源数据一一对应、单位/误差线定义/图注齐全、输出为纯文本 SVG（无二进制）。不做图像后期美化、统计方法创新与论文写作；出版级 300dpi 位图导出不在本 Skill 范围（SVG 为矢量，可由平台工具另行转换）。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，确认字段语义、单位、缺失编码、分析目的（分布/比较/相关/趋势/构成）与目标图型要求。
2. 图上每个数值必须来自源数据的确定性计算；缺失/无效行排除并计数，绝不画成 0。
3. 柱状图必须零基线（对数轴须显式声明且全为正）；误差线必须写明 SD/SEM/95%CI；坐标轴必须带单位。
4. `/app/output/result.json` 含正确 `case_id` 与原 `output_contract` 全部字段；SVG 与 sidecar 作为可编辑产物放 `/app/output`；中间件放 `/app/work`。
5. 不预写图形答案；一切图由脚本对实际输入渲染。

## 执行流程

### 1. 数据落成工作文件并选型

把案例表格存为 `/app/work/data.csv`（或 `.json`），然后：

```bash
python3 /skills/weekly-skill/scripts/figures.py plan \
  --data /app/work/data.csv --params /app/work/plan-params.json --out /app/work/plan.json
```

`plan-params.json` 例：`{"x": "group", "y": "strength", "purpose": "comparison"}`。输出列类型判定（数值/日期/分类）、推荐图型与理由、**不推荐**图型与理由（如 12 类比较不推荐饼图、无序分类不推荐折线、禁止截断基线与双轴）。选型规则见 [chart-rules.md](references/chart-rules.md)。

### 2. 写图规格并渲染

```bash
python3 /skills/weekly-skill/scripts/figures.py plot \
  --data /app/work/data.csv --spec /app/work/spec.json --out /app/work/fig.svg
```

`spec.json` 必填 `chart`（bar/scatter/line/histogram）、`x`/`y` 列、数值轴的 `unit`；可选 `aggregate`（mean/median/sum）、`error`（sd/sem/ci95/null，仅 mean）、`yscale`（linear/log）、`title`、`xlabel/ylabel`、`bins`、`panel_label`。示例：

```json
{"chart": "bar", "x": "group", "y": "strength", "aggregate": "mean", "error": "sd",
 "unit": "MPa", "title": "28-day compressive strength by curing group"}
```

产出 `fig.svg`（Okabe–Ito 色盲友好单色系列 + 位置/直接标签编码，灰度可辨；含标题、轴标目与单位、刻度、图例、误差线定义、图注：N、排除数、聚合口径、数据来源）与 `fig.data.json` sidecar（每个元素的类别、n、数值、误差上下限与像素几何）。护栏：空数据拒绝出图；柱状图拒绝轴范围覆盖（防截断基线）；对数轴拒绝非正值；未定义误差类型拒绝。

### 3. 一致性门禁

```bash
python3 /skills/weekly-skill/scripts/figures.py check \
  --data /app/work/data.csv --spec /app/work/spec.json \
  --svg /app/work/fig.svg --sidecar /app/work/fig.data.json
```

`check` 从数据+规格**重新渲染**，逐元素比对 SVG（标签、几何属性容差 0.01px、全部文本）与 sidecar（数值容差 1e-6）：放大的柱高、移动的散点、篡改的数值、漏掉的类别、被删的单位/误差定义/图注都会被拒绝。修根因，不得绕过。

### 4. 映射到输出契约

把 SVG、sidecar、选型依据与排除计数映射进 `/app/output/result.json`（正确 `case_id` + 原契约字段）。图注必须能独立于正文读懂：变量、单位、聚合口径、误差线含义、样本量与排除数、来源。多图任务对每张图重复 plot+check，面板用 `panel_label` 编号。参见 [runtime-and-output.md](references/runtime-and-output.md)。

## 异常处理

| 情况 | 处理 |
|---|---|
| 空表/全列缺失 | 拒绝出图并如实报告；不画空图冒充结果 |
| 缺失/不可解析值 | 排除并计数写入图注与 sidecar；不画成 0 |
| 类别过多（>12） | plan 提示先归并小类；不硬塞一张图 |
| 样本量不足（每组 n=1） | SD=0 如实呈现并在 caveats 说明；不伪造误差 |
| 对数轴遇非正值 | 拒绝并建议线性轴或数据核查 |
| 中文/特殊符号 | SVG 为 UTF-8 文本，字体族回退 DejaVu Sans/Arial；渲染端缺字体时如实说明 |
| 导出失败/权限不足 | 记录真实错误，保留部分产物并声明限制 |

## 适用范围与资源

适用于表格数据的 bar/scatter/line/histogram 四类基础科研图件与一致性校验；不做地图、网络图、3D、热图与出版排版。95%CI 误差线用 1.96×SEM 正态近似（图注中明示）。

- Python 3.9+ 标准库，无 matplotlib/第三方依赖、无网络、确定性字节级输出。若平台预装 matplotlib 可另行交叉验证，但本 Skill 不依赖它。
- `scripts/figures.py`：`plan` / `plot` / `check`。
- `references/chart-rules.md`：选型规则、编码与可读性约定、误差线口径。
- `references/runtime-and-output.md`：路径、契约映射与自查清单。
- `references/minimal-example.md`：合成示意最小示例（非正式答案）。