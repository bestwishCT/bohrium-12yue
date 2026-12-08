# structure.json 结构与 check 校验规则

Agent 在 `order` 产出的 `blocks.json` 基础上人工组装 `structure.json`：

```json
{
  "sections": [
    {"section_id": "S1", "title": "1. Introduction", "level": 1,
     "heading_block_id": "B004", "block_ids": ["B004", "B005", "B006"]}
  ],
  "tables": [
    {"table_id": "T1", "number": "Table 1", "page": 2, "block_ids": ["B020", "B021"]}
  ],
  "equations": [
    {"equation_id": "E1", "number": "(3)", "page": 3, "block_ids": ["B031"],
     "latex": "E = mc^{2}"}
  ],
  "figures": [
    {"figure_id": "F1", "number": "Figure 2", "page": 4,
     "caption_block_id": "B040", "caption_quote": "Figure 2. 逐字题注片段"}
  ],
  "unreadable": [{"page": 5, "region": "右下角公式", "reason": "扫描模糊，OCR 置信度低"}]
}
```

## 硬性规则（check 子命令逐条编码）

1. **全量覆盖**：`blocks.json` 中每个块必须恰好被一个 section/table/equation 认领一次；漏块、重复认领、未知 block_id 都拒绝。页眉页脚由 `order` 自动隔离在 `excluded_running_elements`，不参与认领，但保留可查。
2. **逐字定位**：figure 的 `caption_quote` 必须逐字出现在其 `caption_block_id` 的文本中；题注块本身必须归属某个 section。
3. **页码一致**：table/equation/figure 的 `page` 必须与其块的实际页码一致。
4. **公式诚实**：equation 必须有非空 `latex`；读不出的公式移入 `unreadable` 并给原因，不许用猜测的 LaTeX 占位。公式编号缺失时 `number` 置 null 并在结果中说明，不得编号造假。
5. **状态诚实**：存在 `unreadable` 或 degraded 提取时，`result.status` 只能是 `partial`（或 `insufficient_evidence`/`failed`），不能是 `complete`。
6. **契约保留**：把当前案例的 `output_contract` 原样复制到 `blocks.json` 顶层 `output_contract` 字段（不改块内容）；`check` 据此核验 `result.json` 的 required 字段、类型与枚举。`result.json` 必须含正确 `case_id`；本结构不得覆盖个案契约字段名。

## 阅读顺序算法（确定性）

- 页眉/页脚：位于页面上下 7% 边带、且数字化归一后文本在 ≥ max(2, ⌈页数/2⌉) 页重复出现的行，或边带内纯页码行。
- 跨栏行：宽度 ≥ 60% 页宽的行视为通栏分隔，把页面切成纵向带；带间自上而下。
- 栏检测：带内行起点 x0 排序后最大间隙 > 8% 页宽、两侧各 ≥ 2 行、且无行横跨分割点时判为双栏；先左栏后右栏。
- 段落切分：同栏相邻行垂直间隙 > 1.6×中位行高，或首行缩进偏移 > 5% 页宽时另起块。
- 块类型启发式：`Figure/Table n` 开头 → caption；短行且匹配编号标题/常见章节词 → heading；References 标题之后 → reference；其余 body。启发式只是初标，Agent 必须人工复核并在 structure 中修正归属。

任何一步与真实版面不符时，以人工核对后的 structure.json 为准并在结果中记录修正，不得修改 lines.json 原始提取来迁就算法。
