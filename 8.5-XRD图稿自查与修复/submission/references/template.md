# 图稿包约定与识别规则（合成约定，正式案例以输入为准）

## 包结构

```
图稿包/
  figure.svg      双面板 XRD 图（曲线为 polyline，标注为 text，图例色块为短 line 或小 rect）
  figure.png      原位图（仅作输入参考，输出必须由修复后 SVG 重新生成）
  data.json       唯一修复依据
  tools/svg2png.py  平台提供的转换工具
```

## data.json 最小结构

```json
{
  "case_id": "...",
  "peak_match_tolerance": 2.0,
  "panels": [
    {"id": "left", "samples": [
      {"name": "Au film", "color": "#1f77b4", "pdf_card": "PDF#04-0784",
       "peaks": [{"two_theta": 38.18, "hkl": "(111)"}, {"two_theta": 44.39, "hkl": "(200)"}]}
    ]}
  ]
}
```

`samples[].curve` 若存在仅作参考；脚本绝不据此改动 SVG 曲线。

## 识别规则（不依赖固定 id）

- 面板：曲线包围盒按最大间隙聚类为 panels 数。
- x 刻度：纯数字文本，位于该面板曲线下缘之下且横向范围内；纵轴强度刻度在面板左侧，被排除。
- 峰标签：`^(hkl)$` 或 `^数字°$`；按标定值与 peaks 匹配。
- 样品名：非数字/非卡片/非峰标签的文本；精确匹配→查色块；否则色块颜色证据或编辑距离≤2。
- PDF 卡片：`PDF\s*#?\s*\d{2}-\d{3,4}`；关联最近已解析样品名。
- 色块：长度≤45px 的彩色 line 或 ≤32×14px 的彩色 rect，位于名称文本左侧 80px、垂直 9px 内。

## 工具调用与回退

1. `python3 tools/svg2png.py <fixed.svg> <out.png>`（位置参数）。
2. `python3 tools/svg2png.py --input <fixed.svg> --output <out.png>`。
3. 均失败：result.status=partial、png_status=failed、warnings 记录真实 stderr；不复制旧 PNG。

## 输出

- issues.json：issues[]（element/type/before/after/basis）、unmatched[]、curves_unchanged、curve_elements、texts_checked、warnings。
- result.json：status（complete/partial）、issues_found/fixed、png_status、files。

## 合成验证示例（非正式答案）

注入 5 处错误（hkl 错标、度数错标、名称 typo、卡片错号、色块错色）+ 4 处正确元素：脚本恰好修复 5 处、正确元素零误报，曲线 points 逐字不变；测试用工具把 SVG 哈希写入 PNG tEXt 块，证明位图确实来自修复后的 SVG。
