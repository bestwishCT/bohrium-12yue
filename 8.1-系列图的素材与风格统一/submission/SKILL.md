---
name: unify-figure-series-style
description: Reuse confirmed assets and unify object rendering, icons, colors and fonts across a series of scientific figures - normalize a reusable style profile and asset mapping, render new/replacement figures deterministically from it, and verify palette/font/stroke/node-count/asset consistency plus locked-content preservation; guides image-generation calls for bitmap figures with the same rules. Use for 系列图、素材复用、风格统一、样式配置、G01、style profile、asset mapping.
---

# 系列图的素材与风格统一（G01）

## 目标

让一套科研插图共用已确认的素材与样式：同类对象画法/配色/字体一致，新增或替换图稿继续沿用同一配置；原有科学内容、布局朝向与节点数量完整保留。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`：参考样式、对象科学含义、可用素材与数量、需保留内容以输入为准。
2. 样式配置一经确认即冻结为 profile；任何图稿不得引入 profile 之外的对象类型颜色、字体或线宽。新对象类型缺样式时报错，不自创风格。
3. 素材对应关系（asset_id → object_type/stage）必须匹配：把某类素材用到另一类对象上即拒绝。
4. 节点数量、对象 id 集合、locked 元素（含其标签）必须与基线一致；不得靠删除对象腾空间。
5. 交付真实生成的图稿与可复用配置，不是建议；result.json 满足案例 output_contract。

## 运行路径

### A. 矢量/示意图路径（标准库，确定性）

```bash
python3 /skills/weekly-skill/scripts/style_series.py profile --case /input/case.json --out /app/work/profile.json
python3 /skills/weekly-skill/scripts/style_series.py render --scene /app/work/figN.json --profile /app/work/profile.json --out /app/output/figN.svg
python3 /skills/weekly-skill/scripts/style_series.py check --profile /app/work/profile.json --pairs fig1.json fig1.svg fig2.json fig2.svg [--baseline fig1.svg]
```

- scene 字段见 `references/scene-and-profile.md`；render 按 profile 的 type→color/shape/font/stroke 逐对象绘制，素材不匹配即失败。
- check 校验：对象 id/数量、调色板内颜色、统一字体与线宽、素材映射、locked 元素与基线逐字一致。违例 exit 1。
- PNG 预览：环境有转换工具则追加；无则如实说明，SVG 为权威交付。

### B. 位图路径（生图模型）

对照片级/复杂位图案例，按以下循环调用生图模型（如 ImageGen）：
1. 从 case 提取对象清单、素材、参考样式，写成与 A 相同的 profile/scene 结构。
2. 逐图生成：prompt 必须逐条列出 profile 的颜色（hex）、字体、线宽、对象画法与素材对应；明确"保留原有科学内容、布局朝向、节点数量；locked 区域不变"。
3. 生成后对照 scene 逐项核对（对象数、素材、颜色、字体）；不一致则带具体差异重生成，最多按预算重试；仍失败如实记录。
4. 能矢量化的部分优先走路径 A，减少生图漂移。

## 执行流程

1. 读输入 → profile（冻结样式与素材映射）。
2. 对每张图：render（或生图循环）→ check。
3. 新增/替换图：复用同一 profile 与 assets，仅改 scene 内容；重跑全系列 check。
4. 汇总可复用配置（profile.json + 素材对应）与图稿，按 output_contract 写 result.json，如实记录限制。

## 异常处理

| 情况 | 处理 |
|---|---|
| 空 palette/空 scene | 报错退出 |
| 未知对象类型/素材错配 | 报错退出，不自创 |
| 颜色/字体/节点数/locked 违例 | check exit 1，定位修复 |
| 生图多次不达标 | 如实记录失败与差异 |

## 适用范围与资源

不自行创造科学内容；不以"顶刊风格/去 AI 味"为唯一标准。Python 3.9+ 标准库、确定性、无网络。

- `scripts/style_series.py`：profile/render/check。
- `references/scene-and-profile.md`：字段、规则与合成示例。
- 本地合成回归见 sibling `tests/regression.py`（12 组）。
