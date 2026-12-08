---
name: plot-battery-cycles
description: Plot battery charge/discharge and cycling performance from CSV test logs and a JSON config with strict unit conversion, config-driven retention baseline, capacity type and coulombic-efficiency definition, honest gap handling and SVG annotations verified against the data. Use for 电池充放电、循环性能作图、比容量、容量保持率、库仑效率、plot_cycles、S02 and tasks providing a CSV log plus 要求.json that require figure.svg and result.json.
---

# 电池充放电与循环性能作图（S02）

## 目标

从电池测试 CSV 记录与 JSON 作图配置生成准确的充放电/循环性能图。所有指标口径以配置为准；缺失测量绝不补造；图中标注必须与数据一致。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md` 与配置 JSON，确认活性物质量及单位、容量单位、容量类型、保持率基准循环、库仑效率定义、目标图宽。配置优先于任何默认值。
2. 单位换算只按配置：质量 g/mg/ug → g；容量 mAh/Ah/uAh → mAh；比容量 = 容量(mAh) / 质量(g)。遇到未知单位立即报错，不得猜测换算。
3. 保持率 = 指定容量类型在第 c 循环的比容量 / 基准循环比容量 × 100。基准循环缺数据时直接失败，不得换用其他循环。
4. 库仑效率按配置定义（discharge_over_charge 或 charge_over_discharge）× 100；某循环缺充/放电任一值时该循环 CE 记为缺失并列入 `missing_ce_cycles`。
5. 缺失循环保持为空缺：不插值、不补零、不造数；曲线在空缺处断开分段绘制；缺失清单写入 result.json。
6. `/app/output/result.json` 含正确 `case_id` 并满足案例 `output_contract` 全部字段；本脚本的 result.json 是数据审计，若契约另有结构，按契约映射后再交付。

## 运行时调用

```bash
python3 /skills/weekly-skill/scripts/plot_cycles.py <数据.csv> <要求.json> /app/output
```

- 仅依赖 Python 3.9+ 标准库；确定性输出，无网络。
- 生成 `/app/output/figure.svg`（双面板：左=充/放电比容量 vs 循环，右=保持率与库仑效率）与 `/app/output/result.json`（逐循环指标、缺失清单、警告、标注值、配置回显）。
- PNG 预览非必需；如环境有可用转换工具可自行追加，失败时如实记录，不影响 SVG 交付。

## 执行流程

1. 读题面与配置，核对 `references/config-schema.md` 中的字段；缺字段或非法值时脚本会拒绝并给出原因。
2. 识别 CSV 布局：宽表（cycle + charge_capacity + discharge_capacity）或长表（cycle + step + capacity）。列名支持常见英文/中文变体；无法识别时用配置 `columns` 显式指定列名。静置等非充放电工步被忽略并记录。
3. 同一循环同一工步出现多条不同记录时取最大值（假定累计式记录）并写入警告；遇到无法解析的行如实记录跳过原因。
4. 运行脚本，检查 stdout 摘要与 result.json：`missing_cycles`、`missing_ce_cycles`、`warnings` 必须逐条能对应到原始 CSV 的真实空缺。
5. 自查标注一致性：figure.svg 中 `annotation-retention` 与 `annotation-ce` 文本的数值必须等于 result.json `annotations` 与 `metrics` 的对应值（脚本已按同一数据源生成，复核防止手工改图引入偏差）。
6. 按案例 output_contract 组织最终 result.json；将本脚本 result.json 的指标、缺失与警告如实并入。

## 异常处理

| 情况 | 处理 |
|---|---|
| CSV 为空/只有表头 | 报错退出，不生成图，不造数据 |
| 基准循环缺失 | 报错退出，提示不得替换基准 |
| 中间循环缺失 | 保留空缺、断线绘制、列入 missing_cycles |
| 未知单位/非法口径 | 报错退出，列出不合法字段 |
| 列名无法识别 | 报错并提示用 columns 显式映射 |
| cycle_range 过滤后无数据 | 报错退出 |

## 适用范围与资源

适用于题目声明的 CSV 列名变体、单位与容量记录方式、配置参数与局部缺失；不支持所有测试仪私有原始格式，不做电化学机理推断。

- `scripts/plot_cycles.py`：解析、换算、指标计算、SVG 渲染与审计输出。
- `references/config-schema.md`：配置字段、列名别名、口径公式与缺失规则。
- 本地合成回归见 sibling `tests/regression.py`（12 组，含空数据、缺失不补造、单位误换算拒绝、口径服从与标注一致性）。
