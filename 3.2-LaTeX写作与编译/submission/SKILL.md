---
name: latex-author-compile
description: Author and repair LaTeX sources with deterministic static lint (environments, braces, math delimiters, labels, citations, includes), an explicit build plan, a bounded compile loop through the preinstalled latex-compiler with honest compiler_unavailable fallback, scope guards for locked blocks, and a verification gate that rejects fabricated PDF or compile success. Use for LaTeX写作、编译报错定位、模板迁移、公式表格引用修复、可重复构建, and tasks providing /input/case.json plus /input/task.md that require compilable .tex deliverables under /app/output.
---

# LaTeX 写作与编译：可编译、可复核、可复现

## 目标

交付能在指定模板与 TeX 发行版下编译通过、结构清楚、可继续编辑的 `.tex` 成果；报错定位到文件/行号/根因；锁定块逐字保留；编译状态诚实——没有编译器就交付静态检查与构建计划，绝不声称存在 PDF。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md` 与 `environment/resources.yaml`（若存在），确认主文件、模板类文件、指定引擎与预装 `latex-compiler` 的声明路径。个案模板要求优先于默认值。
2. 修改源码前记录原文件哈希；任务锁定的公式、表格、声明块必须逐字保留，用 `guard` 校验。
3. 编译成功必须以真实编译器退出码 + 实际生成的 PDF 文件为准；`verify` 会拒绝无产物、无运行记录的成功声明。
4. 数值、公式符号、引用键的改动必须能指回输入材料或原稿意图；不得为消除报错而删除实质内容（删公式、删引用、缩表掩盖溢出）。
5. 中间文件放 `/app/work`，最终 `.tex`、PDF（如实际生成）、`result.json` 放 `/app/output`。尽早保存诚实部分结果。

## 执行流程

### 1. 静态盘点与定位

```bash
python3 /skills/weekly-skill/scripts/latexbuild.py lint --project /app/work/proj --main main.tex --out /app/work/lint.json
```

检查：`\begin/\end` 配对（含行号）、花括号平衡、数学定界符平衡、重复/未定义 label、未定义引用、`.bib` 缺失或未定义引用键、`\input/\include` 文件缺失、重复宏包、缺 `\documentclass`/`document` 环境；给出引擎提示（fontspec/ctex/xeCJK → xelatex）。先修 lint 错误再编译，避免报错级联。

### 2. 生成构建计划

```bash
python3 /skills/weekly-skill/scripts/latexbuild.py plan --report /app/work/lint.json --out /app/work/plan.json
```

计划含引擎、轮次（首编 → bibtex（如有文献）→ 两遍收敛）、编译器解析顺序与失败回退。按 [repair-playbook.md](references/repair-playbook.md) 修复时每次只改一类根因，改后重跑 lint。

### 3. 有界编译循环

```bash
python3 /skills/weekly-skill/scripts/latexbuild.py compile --project /app/work/proj --main main.tex \
  --out /app/work/build --resources environment/resources.yaml
```

编译器解析顺序：`--compiler` 显式指定 → `resources.yaml` 声明的 latex-compiler 路径 → PATH 中的 `latex-compiler`/`latexmk`/`tectonic`/`xelatex`/`pdflatex`。最多 4 轮，单轮 120 秒超时；解析 `.log` 中 `!` 错误与 `l.<行号>` 定位。

**失败回退**：找不到任何编译器时输出 `status: compiler_unavailable`，附完整静态 lint 与构建计划，`result.json` 状态写 `partial` 并列出限制；不得伪造 PDF、日志或"编译通过"。编译器报错时按 playbook 修复源码后重跑，而不是放宽检查。

### 4. 范围保护

```bash
python3 /skills/weekly-skill/scripts/latexbuild.py guard --original /app/work/proj/main.orig.tex \
  --revised /app/work/proj/main.tex --locks /app/work/locks.json
```

`locks.json` 列 `locked_environments`（如 equation/align 整块逐字比对）与 `locked_blocks`（任意逐字片段）。被锁定内容被改动即拒绝。

### 5. 诚实性门禁与交付

```bash
python3 /skills/weekly-skill/scripts/latexbuild.py verify --build /app/work/build/build.json --result /app/output/result.json
```

`result.json` 含 `case_id`、原输出契约字段、实际引擎与轮次、PDF 真实路径（或无）、lint/编译错误记录、改动留痕、限制与不确定性。声称编译成功必须有 build 记录与实际 PDF；编译不可用必须写明限制。对照 [runtime-and-output.md](references/runtime-and-output.md) 自查后交付。

## 异常处理

| 情况 | 处理 |
|---|---|
| 无 TeX 发行版/编译器 | `compiler_unavailable` + 静态 lint + 构建计划，状态 partial，不声称 PDF |
| 缺宏包/字体/模板 cls | 记录真实报错与缺失名；不擅自删宏包掩盖，列人工确认项 |
| 报错级联 | 先修首个根因（lint 定位），重编译再看剩余错误 |
| 宽表溢出 | 调列宽/拆表/三线表规范，不用整体缩放掩盖，数值不改 |
| 引用不收敛 | 检查 bib 键与轮次；仍 unresolved 的键逐条列出 |
| 预算不足 | 保留已修复源码、lint 报告、未完成项与真实编译状态 |

## 适用范围与资源

适用于给定 LaTeX 工程的结构修复、编译定位与可重复构建；不保证任意缺失宏包环境可编译，不虚构发行版状态。

- Python 3.9+ 标准库；真实编译依赖运行环境预装 TeX（按 resources.yaml 声明）。
- `scripts/latexbuild.py`：lint / plan / compile / verify / guard。
- `references/repair-playbook.md`：错误分类、修复策略、轮次与复现记录。
- `references/runtime-and-output.md`：路径、契约、自查清单。
- `references/minimal-example.md`：合成最小工程示例（标注为示意）。
