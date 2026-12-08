# 好任务

LaTeX 写作任务的高频失败是：源码停在第一条报错上无法定位根因，为消错删公式、删引用、缩放宽表掩盖问题，交付一段无法编译的片段或冒充存在的 PDF，以及他人无法按记录复现构建。本作品聚焦一个明确问题：让 Agent 在给定工程与模板下完成"静态定位 → 构建计划 → 有界编译 → 诚实门禁 → 范围保护"的闭环，交付真正可编译、可继续编辑、可复现的 `.tex` 成果。适用对象是需要修复或迁入模板的科研 LaTeX 工程；不处理未提供宏包/字体的凭空安装，不虚构发行版状态。

# 好作品

交付可由 Agent 加载的 `latex-author-compile` Skill：

- `SKILL.md`：从读取 `/input/case.json`、`/input/task.md`、`environment/resources.yaml` 到交付 `/app/output` 的完整流程。
- `scripts/latexbuild.py`：Python 3.9+ 标准库，五个子命令——`lint`（环境配对/花括号/数学定界符/label/引用/bib 键/包含文件/宏包重复，带文件与行号）、`plan`（引擎选择与轮次：ctex/fontspec→xelatex，bib→bibtex 轮，交叉引用→收敛轮）、`compile`（编译器解析顺序：显式 --compiler → resources.yaml 声明的预装 latex-compiler → PATH；最多 4 轮、单轮 120s，解析 `.log` 的 `!` 错误与 `l.行号`；无编译器时输出诚实 `compiler_unavailable` 回退）、`verify`（声称编译成功必须有真实轮次记录与实际 PDF 文件，否则拒绝）、`guard`（锁定环境与逐字片段保护）。
- `references/repair-playbook.md`：错误分类表、修复策略、轮次与复现记录口径。
- `references/runtime-and-output.md`：路径、契约与自查清单。
- `references/minimal-example.md`：合成最小工程与无编译器环境的示意输出。

关键设计：把"编译得通、改得对、交得可用、复现得了"中可机械验证的部分编码为检查——结构错误定位、锁定块逐字比对、编译成功与产物一致性；语义修复（公式含义、表格数值意图）由 Agent 按 playbook 完成并留痕。失败回退是一等公民：没有 TeX 就交付静态检查与构建计划，绝不伪造 PDF。

# 好效果

本地用合成工程完成 15 组回归检查（`tests/regression.py`，python3 直接运行全部通过）：干净工程 lint 通过；环境错配/未定义引用/重复 label/未定义 bib 键/缺失包含文件/数学定界符失衡均被定位；ctex 工程正确选择 xelatex 与 bibtex 轮次；无编译器环境诚实回退且 exit 0；伪造编译成功被门禁拒绝；用明确标注的合成 stub 编译器验证了成功路径（真实轮次记录+产物文件才放行）与失败路径（日志错误解析到行号）；锁定公式被改拒绝、授权散文修改放行；空主文件诚实报告；重复 lint 字节一致。stub 仅用于本地测试编译循环逻辑，不代表真实 TeX 编译结果。

正式三个固定案例与基础 Agent 对照由平台统一运行；本提交不含隐藏案例答案或预置基准分数。已知限制：本机无 TeX 发行版，真实编译效果只能在平台预装 latex-compiler 环境验证；lint 是确定性结构检查，不覆盖全部 TeX 语义错误（如宏展开冲突）；宽表溢出等版式问题需 Agent 结合日志与模板判断，脚本不自动改版式。
