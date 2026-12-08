# design.json 字段与统计口径（合成约定，正式案例以输入为准）

## 字段

| 字段 | 说明 |
|---|---|
| case_id | 案例标识 |
| group_column / individual_column / value_column | raw.csv 列名（必填） |
| replicate_column | 技术重复标识列（可选，仅审计用） |
| groups | 组别列表，决定显示顺序 |
| paired | bool；true 时缺任一条件的个体整体剔除 |
| aggregation | mean 或 median（技术重复聚合规则，默认 mean） |
| error_bar | sd（样本标准差 ddof=1）或 sem（SD/√n） |
| scale | linear 或 log10 |
| ylabel / figure_width_mm | 显示参数 |

## 计算顺序（不可交换）

1. 逐行读原始值；log10 口径先取 log10（要求原值 > 0）。
2. 同 (group, individual) 的技术重复按 aggregation 在 working scale 聚合 → 每个独立个体一个值。
3. 配对剔除：只保留在所有组都有值的个体。
4. n = 个体数；中心值 = working scale 均值（linear 显示算术均值；log10 显示 10^mean，即几何均值）。
5. 误差 = SD 或 SEM（working scale）；log10 显示界 = 10^(mean±err)，非对称。
6. 缺失 cell 跳过并警告；n<2 无误差线；不插补、不造数。

## 合成数值示例（非正式答案）

- 个体值 [1,2,3,4]：算术均值 2.5；样本 SD = √(5/3) ≈ 1.290994；SEM ≈ 0.645497。
- 个体值 [1,10,100,1000]（log10 口径）：log10 后 [0,1,2,3]，均值 1.5 → 几何均值 10^1.5 ≈ 31.6228；SD 仍为 1.290994（log 单位）；显示界 10^(1.5±1.290994)。
- 技术重复 [10,1000]（log10）：聚合 = 10^((1+3)/2) = 100，而不是 505。
- 4 个体 × 3 重复 = 12 行，n 仍为 4。

## 输出一致性

figure.svg 元素带 data-role（point/mean/errorbar/pair）与 data-group/data-individual/data-value/data-lo/data-hi；caption.txt 与 result.json 由同一统计结果生成。figure.png 为 600 dpi 真实 PNG（pHYs=23622 px/m），文本为点阵近似，SVG 为权威可编辑稿。
