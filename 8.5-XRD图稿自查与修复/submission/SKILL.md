---
name: fix-xrd-figure
description: Self-check and repair a dual-panel XRD figure package strictly against data.json - fix peak hkl/degree labels via tick calibration, sample names via legend-color evidence, PDF card numbers and legend swatch colors, never touch curve geometry, report every fix with its data basis in issues.json, and regenerate figure.png from the fixed SVG via the package tool. Use for XRD图稿自查、修复、fix_figure、S01、峰位标签、PDF卡片、图例颜色.
---

# XRD 图稿自查与修复（S01）

## 目标

对约定双面板模板的 XRD 图稿包（figure.svg、figure.png、data.json、tools/svg2png.py）逐项自查标注错误并只修复错误：峰位标签、样品名称、PDF 卡片编号、图例颜色。实验曲线数据与原本正确的内容一律保持原样。

## 不可违反的约定

1. 每一项修改必须引用 data.json 的具体条目作为依据；没有依据不改、不报。
2. 曲线几何（polyline points / path d）绝不修改；脚本在写出前校验曲线属性串前后逐字一致，不一致即拒绝输出。
3. 原本正确的元素不得误报误改；无法与数据对应且无证据裁定的标签记入 `unmatched` 保持原样，不猜测。
4. figure.png 必须由修复后的 figure.svg 重新生成；转换工具不可用时如实报告 partial，绝不拿旧位图冒充一致。
5. 不做物相识别、晶体结构分析或新材料学结论；不扩展为任意图修复。

## 运行时调用

```bash
python3 /skills/weekly-skill/scripts/fix_figure.py <图稿包目录> /app/output
```

- Python 3.9+ 标准库；确定性；无网络。
- 生成 `/app/output/figure.svg`、`figure.png`（经包内工具）、`issues.json`、`result.json`。
- 工具调用：先尝试 `python3 tools/svg2png.py <in.svg> <out.png>`，再尝试 `--input/--output` 形式；均失败则记录真实错误输出。

## 检查与修复规则（全部编码在脚本中）

1. 面板划分：按曲线 polyline 的像素包围盒聚类成 data.json 声明的面板数。
2. 刻度标定：每个面板用位于曲线下缘之下、面板横向范围内的纯数字刻度文本做像素→2θ 线性拟合（纵轴强度刻度被位置规则排除）。
3. 峰位标签：`(hkl)` 或 `数字°` 文本按 x 位置换算 2θ，与面板内各样品 peaks 匹配（容差默认 2°，可由 data.json `peak_match_tolerance` 覆盖）；hkl 或数值不符才改文本，位置不动；无匹配峰记 unmatched。
4. 样品名称：与面板样品名精确一致→检查图例色块颜色；不一致→优先用邻近色块颜色匹配样品（证据充分），否则仅允许编辑距离 ≤2 的模糊纠正；跨面板同名且无色块证据时记 unmatched。
5. PDF 卡片：正则识别 `PDF#xx-xxxx`，关联最近已解析样品名，与 data.json `pdf_card` 不符才改。
6. 图例颜色：色块（短 line/小 rect）颜色与对应样品 `color` 不符才改。

## 执行流程

1. 读 `/input/case.json`、`/input/task.md`，确认图稿包路径与 data.json 结构（见 `references/template.md`）。
2. 运行脚本；核对 stdout 的 issues_fixed/unmatched/png_status。
3. 复核 issues.json：每条 before/after/basis 必须能在 data.json 中找到依据；抽查修复后 SVG 文本与曲线 points 未变。
4. 若 png_status=failed：如实保留 partial 状态与错误详情，不伪造位图。
5. 按案例 output_contract 映射最终 result.json。

## 异常处理

| 情况 | 处理 |
|---|---|
| 缺 figure.svg / data.json | 报错退出 |
| data.json 无 panels/样品缺 name/color | 报错退出 |
| 面板刻度 <2 无法标定 | 该面板峰标签记 unmatched |
| 标签无匹配峰/无证据裁定 | unmatched，保持原样 |
| 转换工具缺失/失败 | partial + 真实错误，SVG 修复照常交付 |
| 曲线几何意外变化 | 内部校验失败，拒绝输出 |

## 适用范围与资源

限约定双面板 XRD 模板；模板字段假设见 `references/template.md`（正式案例以输入为准，脚本按内容+位置识别，不依赖固定 id）。本地合成回归见 sibling `tests/regression.py`（8 组，含注入错误精确命中、无误报、曲线逐字不变、PNG 哈希证据、工具失败诚实降级）。
