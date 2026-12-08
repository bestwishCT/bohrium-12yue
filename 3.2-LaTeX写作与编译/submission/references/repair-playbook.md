# 错误分类与修复策略

## 定位原则

- 先看 lint 报告的结构错误（环境配对、花括号、数学定界符），再看编译日志；结构错误会引发级联报错。
- 日志错误取 `!` 行与随后 `l.<行号>`；同一根因只修一次，修后重编译确认剩余错误。
- 不为消错删除实质内容：公式、表格数值、引用、模板必填项不得静默移除。

## 常见根因与修复

| 症状 | 根因 | 修复 |
|---|---|---|
| `\begin{align} ended by \end{equation}` | 环境名不匹配 | 按原意改回正确环境名，保留公式内容 |
| `Missing $ inserted` | 数学符号用在文本模式 | 补数学定界符，不改符号含义 |
| `Undefined control sequence` | 宏包未加载/命令拼写 | 核对宏包与命令拼写；加载顺序按依赖 |
| `Environment xxx undefined` | 缺宏包（如 amsthm） | 补宏包；环境无预装时记录缺失并给替代方案待确认 |
| `There were undefined references` | 轮次不足或 label 缺失 | 补齐 label，按 plan 轮次重编译 |
| `Citation xxx undefined` | bib 键不一致/缺 bibtex 轮 | 核对键名，执行 bibtex/biber 轮 |
| `Overfull \hbox` 宽表 | 列宽/内容超版心 | 调列宽、拆表、改三线表；禁止整体缩放掩盖与改数值 |
| 中文乱码/字体报错 | 引擎与宏包不匹配 | ctex/fontspec 用 xelatex；记录字体依赖 |
| `File xxx.cls not found` | 模板类文件缺失 | 记录缺失名与来源，列入人工确认，不伪造模板 |

## 编译轮次与复现记录

- 无引用无交叉引用：1 轮；有 bib：engine → bibtex → engine ×2；有交叉引用无 bib：engine ×2–3。
- 记录：TeX 发行版与版本（实际可查时）、引擎、宏包清单、编译命令与轮次、每轮退出码、日志错误、产物哈希。
- 他人按记录应能复现同一产物；无法确认的版本信息如实记未知。

## 诚实状态口径

- `compiled`：真实退出码 0 且 PDF 实际存在。
- `failed`：编译器报错，附定位与已尝试修复。
- `compiler_unavailable`：环境无编译器；交付静态 lint + 构建计划，状态 partial。
- 任何状态下不得声称未发生的编译、未生成的 PDF 或未安装的发行版。
