# 运行时路径与输出自查

## 路径

- 输入：`/input/case.json`、`/input/task.md`；工程材料按案例声明路径；`environment/resources.yaml` 声明预装工具（含 latex-compiler）。
- 工作区：`/app/work/proj/`（源码副本，保留 `main.orig.tex` 原稿）、`/app/work/lint.json`、`/app/work/plan.json`、`/app/work/build/`。
- 交付：`/app/output/` 下最终 `.tex` 及配套文件、实际生成的 PDF（如有）、`result.json`。
- Skill 挂载：`/skills/weekly-skill/`。

## result.json 要点

- `case_id` 与原输出契约全部字段。
- `compiled`（布尔，与 build.json 一致）、`engine`、`passes`（命令/退出码/日志错误）、`pdf` 真实路径或 null。
- 改动留痕：文件、位置、改动前后、依据（原稿意图/材料/模板要求）。
- `limitations`/`uncertainties`：编译器缺失、宏包/字体缺失、未收敛引用、人工确认项。

## 交付前自查

1. lint 错误清零或逐条说明无法修复的真实原因。
2. 锁定环境/片段经 `guard` 逐字校验通过。
3. 编译声明与 build.json、实际 PDF 一致；`verify` 通过。
4. 表格数值、公式符号与输入材料一致；未用缩放/删内容掩盖问题。
5. 复现记录含引擎、轮次、命令、依赖；未知项如实标注。
6. 部分完成明确列出未完成项，不标 complete。
