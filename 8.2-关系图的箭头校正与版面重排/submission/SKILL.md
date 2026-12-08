---
name: fix-relation-graph-layout
description: Correct arrows and re-arrange relation/flow/mechanism diagrams strictly from the given node-and-relation list - deterministic layered vertical/horizontal layout, exact directed/bidirectional/undirected arrow markers, geometric direction verification, overlap detection and full node/label/edge completeness; guides image-generation repair for bitmap inputs with the same verified relation list. Use for 关系图、箭头校正、版面重排、流程图、机制图、横版竖版、G02、relayout.
---

# 关系图的箭头校正与版面重排（G02）

## 目标

按输入给定的正确节点连接关系与箭头方向修正关系图，并按目标版面（横版/竖版）重排，使节点、标签、连线完整清楚、无遮挡。正确关系完全来自输入；不发现新机制、不下新结论。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md`：节点清单、关系清单（source/target/kind/含义）、目标版面、允许修改范围以输入为准。
2. 每条边的方向类型精确落实：directed 仅终点箭头；bidirectional 两端箭头；undirected 无箭头。箭头尖端必须指向 target。
3. 不得靠删除节点、标签或关系腾空间；重排后节点/标签/边集合与清单完全一致。
4. 节点框互不重叠；版面流向与 orientation 一致（vertical 逐层向下，horizontal 逐层向右）。
5. 交付真实修改后的图稿与修改说明；result.json 满足案例 output_contract。

## 运行路径

### A. 结构化路径（标准库，确定性）

```bash
python3 /skills/weekly-skill/scripts/relayout.py render --graph /app/work/graph.json --out /app/output/figure.svg --layout /app/work/layout.json
python3 /skills/weekly-skill/scripts/relayout.py check --graph /app/work/graph.json --svg /app/output/figure.svg
```

- graph.json 字段见 `references/graph-schema.md`。render 用最长路径分层（环检测后确定性兜底并警告），按标签估宽定框，边裁剪到框边界并加对应箭头 marker。
- check 校验：节点/标签/边集合与数量、marker 与 kind 一致、箭头尖端几何指向 target、节点框不重叠、分层流向符合 orientation。违例 exit 1。
- 原图为图片时：先按输入清单把正确关系结构化为 graph.json（错误连线只以输入清单为准修正），再 render 出可直接使用的矢量图；需要位图时用环境转换工具导出。

### B. 位图修补路径（生图模型）

必须在原图像素上修补时：把 graph.json 逐边写成 prompt 约束（"A→B 单向箭头，尖端在 B；C—D 无箭头；竖版；保留全部 N 个节点与标签"），调用生图模型；生成后对照清单逐项核对方向与完整性，不一致带差异重试；仍失败如实记录。能走路径 A 优先走 A。

## 执行流程

1. 读输入 → 结构化 graph.json（只含输入给定的正确关系）。
2. render → check；有违例先修根因（清单或布局），不改检查阈值。
3. 写修改说明：逐条列出修正的连线（原方向→正确方向）与版面变化。
4. 按 output_contract 写 result.json，附完整性与方向核对结果。

## 异常处理

| 情况 | 处理 |
|---|---|
| 空节点清单 | 报错退出 |
| 边引用未知节点/自环 | 报错退出 |
| 关系环 | 确定性兜底分层 + 警告，完整性保持 |
| 方向/完整性/重叠违例 | check exit 1，定位修复 |
| 生图多次不达标 | 如实记录失败与差异 |

## 适用范围与资源

不做生物学机制发现；模板为分层框线图，复杂手绘风格走路径 B。Python 3.9+ 标准库、确定性、无网络。

- `scripts/relayout.py`：render/check。
- `references/graph-schema.md`：字段、布局与校验规则、合成示例。
- 本地合成回归见 sibling `tests/regression.py`（11 组）。
