# 清洗规则配置（rules.json）

规则外置为可读 JSON。每个操作必须带非空 `reason`，写明依据（数据字典条目、清洗工单条目或单位定义）。脚本拒绝任何未列出的动作。

## 顶层结构

```json
{
  "missing_tokens": ["", " ", "NA", "N/A", "NULL", "NaN", "-999", "ND"],
  "columns": { "<列名>": { "operations": [ { "action": "...", "reason": "..." } ] } },
  "dedupe": { "key": ["sample_id", "date"], "keep": "first", "reason": "..." },
  "outlier_flags": { "<列名>": { "min": 0, "max": 100000, "reason": "..." } }
}
```

- `missing_tokens`：缺失编码全集。字典未声明的编码（如某表用 `-999`）必须先由字典/工单确认再加入；不得自行猜测。
- 操作按声明顺序逐列执行；后一操作看到的是前一操作的结果。
- `outlier_flags` 的上下限使用**清洗后单位**（若该列做了单位换算）。

## 允许的动作

| 动作 | 语义 | 关键参数 | 留痕 |
|---|---|---|---|
| `to_missing` | 把声明的缺失编码归一为空值 | `tokens` | 原编码 → ""，理由 |
| `convert_unit` | 数值 × factor，显式 from/to | `from`, `to`, `factor>0`, 可选 `decimals` | 原值 → 新值；check 验证 新值=原值×factor |
| `parse_number` | 去除千分位等混排字符，不改变数值 | `strip`（字符列表） | 原串 → 规范串 |
| `normalize_key` | 主键去空格、压缩空白、统一大小写 | `case`: upper/lower | 原键 → 规范键 |
| `normalize_date` | 按声明格式解析并输出 ISO 日期 | `formats`（strptime 列表） | 原日期串 → ISO |
| `trim_text` | 去首尾空白 | 无 | 原串 → 新串 |

共同约束：

1. 缺失值永远不进入 `convert_unit/parse_number/normalize_key/normalize_date/trim_text`；缺失只能保持缺失。
2. 不可解析的值原样保留，并在运行日志中记录跳过原因，进入人工确认清单。
3. `decimals` 只在工单明确要求有效位时使用；未声明时保留浮点全精度（repr），不静默丢精度。
4. 禁止动作（会被拒绝）：`impute`、`fill`、`fillna`、`interpolate`、`mean_fill`、`median_fill`、`drop_column`、`replace_value`、`smooth` 等一切补造或掩盖源值的操作。

## 单位换算备忘

- 1 mg/L = 1000 µg/L（factor=1000）；1 mg/L = 1 µg/mL（factor=1，两者等价，勿误乘 1000）。
- 换算方向以工单目标单位为准；`check` 的可逆性验证会拒绝方向写反的因子。
- 混合单位列：先按字典拆分行级单位，再声明换算；单位不明的行跳过并标记。

## 去重

- `dedupe.key` 必须是真实主键（样品编号+时间戳等），在键规范化之后比较。
- `keep: first|last` 按工单声明；每条删除记录写明保留行与理由。
- 同键不同值＝主键冲突：不要声明去重，保留全部行并交人工裁定。

## 异常值

- 判据优先用字典的物理上下限；分布判据（如 IQR）只用于提示，不自动删行。
- 本题约定异常值默认 `flag_only`：保留原值，报告列出超界条目与界限。