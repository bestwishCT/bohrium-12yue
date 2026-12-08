---
name: bio-sample-errorbar-plot
description: Aggregate technical replicates to independent biological samples, honor paired designs, compute means and SD/SEM error bars on linear or log10 scales exactly per design.json, and emit figure.svg, 600 dpi figure.png, an English caption.txt and audited result.json that all agree. Use for 生物实验样本计数、误差线、技术重复、配对设计、几何均值、make_plot、S04 and tasks providing raw.csv plus design.json.
---

# 生物实验样本计数与误差线（S04）

## 目标

按给定实验设计完成样本汇总、统计作图与英文图注。核心原则：技术重复先聚合到独立个体；n 数独立个体不数检测行；配对缺条件整体剔除；线性用算术均值、对数用几何均值；图、误差线、图注、result.json 四者一致。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md`、`design.json`。组别、个体/重复标识列、配对、误差线类型（sd/sem）、口径（linear/log10）、聚合规则全部以 design.json 为准，不得自选统计方法。
2. 技术重复先在 working scale 聚合（linear=原值，log10=log10(原值)），再算 n、中心值与误差。log10 口径要求所有原始值 > 0，违反即报错，不得截断或补造。
3. 配对设计中缺少任一条件数据的个体整体剔除并记录；不得为其补造另一条件数值。
4. 中心值：linear=算术均值；log10=10^(mean(log10))（几何均值）。误差线：样本 SD（ddof=1）或 SEM=SD/√n，在 working scale 计算；log10 时显示为 10^(mean±err) 的非对称界。n<2 时不画误差线并如实说明。
5. 缺失测量跳过并写警告，绝不插补；caption.txt 的 n、口径、误差线描述必须与图中元素一致（同源生成）。
6. 不新增显著性检验或科学结论；`/app/output/result.json` 满足案例 output_contract，本脚本 result.json 作为统计审计并入。

## 运行时调用

```bash
python3 /skills/weekly-skill/scripts/make_plot.py <raw.csv> <design.json> /app/output
```

- Python 3.9+ 标准库（含同目录 `miniraster.py`），确定性、无网络。
- 生成 `figure.svg`（散点+配对连线+均值线+误差线，全部带 data-role/data-value 等可审计属性）、`figure.png`（600 dpi，pHYs 写入真实分辨率）、`caption.txt`（英文图注）、`result.json`。
- PNG 由内置软件光栅器绘制：文本用 5×7 ASCII 点阵字体（小写用大写字形），是预览近似；SVG 才是可编辑权威图稿。此限制须如实告知。

## 执行流程

1. 核对 design.json 字段（见 `references/design-schema.md`）；非法误差线类型/口径/聚合规则会被脚本拒绝。
2. 运行脚本；检查 stdout 的各组 n 与 excluded 列表。
3. 复核一致性：SVG 中 data-role="point" 的 data-value 应等于 result.json `groups.*.values_display`；mean/errorbar 的 data-value/data-lo/data-hi 对应中心值与误差界；caption 中 "n = k" 与 result 一致。
4. 检查 warnings：每条缺失/跳过必须能对应 raw.csv 的真实空cell。
5. 按案例 output_contract 映射最终 result.json，如实并入排除个体、聚合规则与限制。

## 异常处理

| 情况 | 处理 |
|---|---|
| raw.csv 无数据行 | 报错退出，不造数据 |
| log10 遇到 ≤0 值 | 报错退出，不 clamp |
| 配对个体缺条件 | 整体剔除，记录 excluded_individuals |
| 某组聚合后 n=0 | 报错退出 |
| n=1 | 无误差线，caption 说明 |
| 未知误差线/口径/聚合规则 | 报错退出 |

## 适用范围与资源

适用于题目声明的组别数、重复次数、配对/非配对、sd/sem、linear/log10 变化；不做 p 值、不选新方法。注意"技术重复"是实验设计概念，与散点视觉重叠无关（本脚本用确定性 jitter 分开散点）。

- `scripts/make_plot.py`：聚合、统计、SVG/PNG/caption/result 生成。
- `scripts/miniraster.py`：标准库光栅器与 PNG 编码（600 dpi pHYs）。
- `references/design-schema.md`：字段、公式与合成数值示例。
- 本地合成回归见 sibling `tests/regression.py`（12 组）。
