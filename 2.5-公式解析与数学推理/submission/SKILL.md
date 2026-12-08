---
name: equation-parse-and-verify
description: Parse publisher MathML formulas to structure-checkable LaTeX with source ids, build symbol tables separating stated/inferred/common-knowledge definitions with verbatim locators, and recompute numeric claims with dimensional analysis to catch unit and magnitude errors; honest partial/insufficient_evidence when formula representation is missing. Use for 公式解析、公式转LaTeX、变量表、推导核验、数值代入、符号一致性、MathML, and tasks providing /input/case.json plus artifacts/publisher-source.xml or artifacts/source-formulas.xml, requiring /app/output/result.json.
---

# 公式解析与数学推理：结构还原 + 符号溯源 + 量纲复算

## 目标与边界

把实际论文公式（出版商 XML 中的 MathML 节点）还原成可校验 LaTeX，给每个符号可回原文的定义，对可计算公式做带量纲的代入复算。数学对象以实际材料为准，不按旧学科标签补写；没有公式表示的案例走真实缺失分支。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md`、`environment/resources.yaml`；公式输入为案例提供的 `artifacts/publisher-source.xml`（原样副本）与 `artifacts/source-formulas.xml`（派生子集，保留 MathML 与来源 ID），实际挂载路径以输入声明为准。公式目录不是线性化答案，推导须自己做。
2. 符号定义分三类：`stated`（原文定义，必须逐字引文+定位）、`inferred`（上下文推断，必须写依据）、`common_knowledge`（常识补充，必须显式标注）。不得把猜测写成原文定义。
3. 每个公式的每个符号必须有定义条目或显式 symbol_gap；漏项拒绝。
4. 数值核验必须带单位做量纲分析；单位不符、数量级偏差、除零等如实报告，不掩盖。
5. 缺失分支：原快照没有公式表示/可复算数据时，状态只能 `partial` 或 `insufficient_evidence`；不得反推公式、不得把未知填 0、不得伪造 evaluations。
6. `/app/output/result.json` 含正确 `case_id` 与案例 `output_contract` 全部字段；中间文件在 `/app/work`；尽早保存诚实部分结果。

## 执行流程

### 1. 解析 MathML

```bash
python3 /skills/weekly-skill/scripts/eqcheck.py parse --xml /input/artifacts/source-formulas.xml --out /app/work/formulas.json --case-id 实际case_id
```

确定性转换：mfrac/msub/msup/msubsup/msqrt/mroot/mfenced/munder(over)/mtable、希腊字母与算符映射，保留 formula_id 与 source_id，输出符号清单。不支持的节点诚实记入 `unparsed`（带原因），绝不猜转。把案例 `output_contract` 复制到 formulas.json 顶层。

### 2. 建变量表（variables.json）

对照原文（PDF 用 pdf-text-tool 提取真实文本存 `/app/work/source.txt`）逐符号填写：`{formula_id, symbol, definition_kind, definition_quote, source_locator, unit, notes}`。symbol 必须真实出现在该公式；stated 的引文必须逐字存在于 source.txt。读不出定义的符号写 `symbol_gaps`（formula_id、symbol、reason）。格式见 [formats.md](references/formats.md)。

### 3. 数值代入核验

对可计算公式写表达式与绑定（每个符号 value+unit），声明容差后复算：

```bash
python3 /skills/weekly-skill/scripts/eqcheck.py evaluate --expr "0.5*m*v**2" --bindings /app/work/bindings.json --reported /app/work/reported.json --tolerance 0.01 --out /app/work/eval-V1.json
```

安全 AST 求值（+ - * / ** 与 sqrt/exp/log/sin/cos/tan/abs），全程 SI 量纲跟踪：加减要求量纲一致、超越函数要求无量纲、sqrt 检查指数奇偶；报告值按单位换算到 SI 后比较。verdict：within_tolerance / deviation / unit_mismatch / error（除零、无绑定等），中间值全部落盘可复算。支持词头（m/µ/k/M…）与复合单位（kg*m^2/s^2）、degC/degF 仿射换算。

### 4. 推导说明

关键推导拆成可检查步骤写入结果：每步注明所用假设/近似/边界条件与跨公式依赖（引用 formula_id）。推导是 Agent 的数学工作，脚本负责其中可计算步骤的复算；不可计算的步骤如实标注。

### 5. 门禁校验

```bash
python3 /skills/weekly-skill/scripts/eqcheck.py check --formulas /app/work/formulas.json --variables /app/work/variables.json --evaluations /app/work/evaluations.json --result /app/output/result.json --source-text /app/work/source.txt
```

拒绝：伪造符号、stated 缺逐字引文/定位、符号漏项、inferred 无依据、evaluation 引用不存在公式、缺失分支伪造复算或标 complete、unparsed 存在却标 complete、契约缺字段、公式无追溯。

### 6. 组装结果

result.json：公式表（formula_id、source_id、LaTeX、符号）、变量表（含定义类别与定位）、推导步骤与假设、evaluations（表达式、绑定、中间值、verdict）、unparsed/symbol_gaps、uncertainty、状态。缺失分支明确写缺什么、能核对什么（指标与条件仍可核对）。

## 异常处理

| 情况 | 处理 |
|---|---|
| XML 损坏/公式截断 | parse 报错或 unparsed + 原因，状态 partial |
| 符号歧义/单位缺失 | symbol_gaps 或 unit null + uncertainty，不猜 |
| 代入无解/除零 | verdict error + 真实原因 |
| 无公式表示的案例 | partial/insufficient_evidence，只核对明确指标与条件 |
| 图像公式无 MathML | 人工转录 LaTeX 并标注来源方式，逐符号对照 |

## 资源

- `scripts/eqcheck.py`：parse / evaluate / check，Python 3.9+ 标准库，确定性。
- `references/formats.md`：变量表、绑定、单位文法、verdict 口径。
- `references/minimal-example.md`：合成最小示例（非正式答案）。
