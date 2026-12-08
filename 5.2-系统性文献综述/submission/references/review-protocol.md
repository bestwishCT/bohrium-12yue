# 综述方案模板与判定规则

## 1. 方案结构（protocol.json）

```json
{
  "research_question": "对象/干预/对照/结局的结构化问题",
  "version": "1.0",
  "conflict_rule": "纳入与排除条款同时命中时，priority 数值小者生效；无法裁定则待定",
  "searches": [
    {"database": "库名（快照来源）", "fields": "title/abstract", "query": "可执行布尔检索式",
     "date_range": "起止年份", "language_limits": "语言或 none", "intent": "本段检索式意图",
     "executed": true, "search_date": "实际执行日期"}
  ],
  "criteria": [
    {"clause_id": "E1", "type": "exclude", "rule": "可判定的排除条件", "priority": 1},
    {"clause_id": "I1", "type": "include", "rule": "可判定的纳入条件", "priority": 2}
  ],
  "quality_scale": {
    "dimensions": [
      {"name": "design", "anchor_low": "低分锚点描述", "anchor_high": "高分锚点描述"},
      {"name": "reporting", "anchor_low": "...", "anchor_high": "..."}
    ],
    "score_min": 0, "score_max": 3
  }
}
```

要点：

- 检索式写真实可执行的布尔逻辑、同义词与字段限制；每段写 `intent`。给定但未执行的检索 `executed:false`，不写执行日期。
- 条款必须可判定（对象、设计、结局、时间、语言、全文可得性等），`priority` 全局唯一，用于条款冲突裁定。
- 至少一条纳入与一条排除条款；至少两个质量维度，各带低/高锚点。
- 方案在 `screen` 时按内容哈希冻结；`quality` 与 `synthesize` 会核对哈希。中途放宽标准会被拒绝；正式修订须换 `version` 并重新筛选。

## 2. 两轮筛选规则

- round1（题录级）：仅依据题录/摘要判断。排除必须引用排除条款 + 逐字引文 + 理由；纳入写理由即可进入全文轮。
- round2（全文级）：
  - round1 排除者固定 `not_applicable`，不得复活。
  - `include`：引用纳入条款、`fulltext_available:true`、逐字证据。仅凭题录不得纳入。
  - `exclude`：引用排除条款 + 逐字证据 + 理由。
  - `pending`：写明 `gap`（缺失信息与补齐路径），如全文不可得、结局未报告。
- 每个来源恰好一条记录；脚本重算 identified / round1_excluded / round2_excluded / pending / included。

## 3. 质量评价与等级规则

- 只对纳入集评价；逐维整数打分，范围来自量表。
- 每条评价至少一条逐字证据（如随机化、盲法、结局定义的原文位置）。
- 总体等级由分数确定性计算，不允许事后手调：
  - 均值 ≥ score_min + 5/6 × 量程 → `high`
  - 均值 ≥ score_min + 1/2 × 量程 → `moderate`
  - 其余 → `low`
  - 0..3 量表即：≥2.5 high，≥1.5 moderate，否则 low。
- `note` 必须说明该等级如何影响后续结论（如"低质量研究的阳性结果降权呈现"）。

## 4. 综合论断规则

- `finding`：证据只能来自纳入集，逐字回链；`quality_note` 说明质量等级如何支撑该论断。
- `conflict`：至少两个不同纳入来源的相反证据并列；写明取舍或保持未决。
- `gap`：写 `search_scope`（在什么检索范围内、按什么条件排除后仍未见），不得把检索遗漏写成领域空白。
- `flow` 必须与筛选重算一致；`scope_statement` 声明快照边界。
- 禁止绝对化断言（穷尽/全部文献/尚无人研究等）；明确否定的边界声明（如"不声称全局召回"）允许。
