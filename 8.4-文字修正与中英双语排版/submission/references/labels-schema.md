# labels.json 字段与排版规则（合成约定，正式案例以输入为准）

```json
{
  "case_id": "...",
  "target_language": "en",
  "font": {"family": "Arial", "size_pt": 10},
  "replacements": [
    {"element_id": "t1", "zh": "反应堆", "en": "Reactor", "max_width_mm": 30}
  ]
}
```

- target_language ∈ zh / en / bilingual；对应语言字段必填且非空。
- max_width_mm 可选；缺省读元素 data-max-width；再无则不约束宽度（仍查重叠）。
- SVG 用户单位按 mm；font-size(pt) × 25.4/72 → mm。

## 排版规则

- 单语：先缩字号（每步 0.5pt，下限 6pt）至估宽 ≤ max_width；仍超则按空格（英文）或逐字（中文）换行。
- 双语：固定两行（zh 行 + en 行），缩字号下限 5pt；仍超宽报 overflow_warn，不截断。
- 估宽：CJK 字符 1.0em，其他 0.55em。
- 多行用 tspan（x 对齐，dy=1.25×字号）。

## check 校验项

- 语言纯度：en 版目标标签不得含 CJK。
- 逐字完整：en 行按空格连接 == 给定 en；zh 去空格 == 给定 zh；bilingual 第一行 == zh、其余连接 == en。
- 非目标保留：与 --original 相比，除目标子树外所有元素规范化序列化逐字相等。
- 重叠：文本包围盒两两不重叠；文本与非背景矩形不重叠。

## 合成示例（非正式答案）

"Reactr"→"Reactor"（en）；"High-pressure catalytic reactor" 在 max_width=20mm 下缩到 6pt 仍超宽→换行，连接后仍逐字等于原句（限定语 High-pressure/catalytic 不丢）；把 en 输出改成"反应堆"→check 报 "CJK found in English"。
