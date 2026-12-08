---
name: relabel-bilingual-figure
description: Correct figure text labels strictly from the given replacement/zh-en table, produce the exact required language version (zh/en/bilingual), fit long labels by shrinking/wrapping without dropping scientific qualifiers, keep non-target graphics byte-identical, and verify language purity, verbatim completeness and label overlap. Use for 文字修正、中英双语排版、标签核对、错字、符号、单位、长标签、G04、relabel、bilingual labels.
---

# 文字修正与中英双语排版（G04）

## 目标

按给定准确文本/中英对照表修正图中标签并排版，输出案例要求的语言版本；文字准确完整易读，非目标图形与关系保持原样。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md`、对照表：替换文本、术语写法、目标语言、字体要求以输入为准；不自行决定术语翻译。
2. 替换文本逐字落实：不得为缩短长度删除科学限定语；不得因提问语言是中文就把要求英文的图改成中文。
3. 语言版本严格：en 版标签不得含 CJK；zh 版用给定中文；bilingual 版中文行+英文行齐全。
4. 只改声明的目标 <text> 元素；其他元素（图形、颜色、指示关系）写出后重解析逐字比对，任何差异丢弃输出。
5. 长标签先缩字号（≥6pt，双语 ≥5pt）再换行；仍超宽如实报 overflow_warn，不截断文字。
6. 标签之间、标签与图形之间不得重叠（check 用估算包围盒检测）。

## 运行路径

### A. 矢量路径（标准库，确定性）

```bash
python3 /skills/weekly-skill/scripts/relabel.py apply --svg figure.svg --labels labels.json --out /app/output
python3 /skills/weekly-skill/scripts/relabel.py check --svg /app/output/figure.svg --labels labels.json --original figure.svg
```

- labels.json 字段见 `references/labels-schema.md`。SVG 用户单位按 mm 处理，pt 字号 ×25.4/72 换算。
- apply 产出 figure.svg + label_report.json（逐条 before/after_lines/language/font_size/fit）。
- check 校验语言纯度、逐字完整、非目标保留、标签重叠；违例 exit 1。

### B. 位图路径（生图模型）

位图标签：把对照表逐条写成 prompt（"仅将标签 X 的文字改为『…』，字体 …，其余图形/颜色/箭头逐像素不变；输出英文版"），调用生图模型；生成后逐标签 OCR/目视核对逐字与语言版本，非目标区域与底图比对；不一致带差异重试，失败如实记录。能走路径 A 优先 A。

## 执行流程

1. 读输入 → labels.json（只含给定准确文本）。
2. apply → 读 label_report：fit=shrunk/wrapped 的条目确认文字仍完整。
3. check（带 --original）→ 全绿才交付。
4. 标签核对结果（label_report）与图稿一并交付；按 output_contract 写 result.json。

## 异常处理

| 情况 | 处理 |
|---|---|
| 缺对应语言文本/未知目标/空表 | 报错退出 |
| 不支持的语言版本 | 报错退出 |
| 语言不纯/文字被截断/非目标被改/重叠 | check exit 1 |
| 缩到最小仍超宽 | overflow_warn 如实记录 |

## 适用范围与资源

限中英双语与给定准确文本；不新增翻译。Python 3.9+ 标准库、确定性、无网络。宽度估算 CJK 1.0em、ASCII 0.55em，是排版近似，正式字体度量以渲染环境为准。

- `scripts/relabel.py`：apply/check。
- `references/labels-schema.md`：字段、排版规则与合成示例。
- 本地合成回归见 sibling `tests/regression.py`（11 组）。
