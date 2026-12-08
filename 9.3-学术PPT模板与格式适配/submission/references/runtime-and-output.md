# 运行与输出契约

## 路径

- 输入：`/input/case.json`、`/input/task.md`、真实模板 pptx（或模板文本规范）与起始 deck；以实际文件为事实依据。
- 中间：`/app/work/`（template-report、spec.json、sources.json、adapted.pptx、fit-report.json）。
- 交付：`/app/output/`（result.json、adapted.pptx、fit-report.json、导出 PDF/PNG、渲染与偏差记录）。

## result.json

案例提供 `output_contract`（JSON Schema）时严格照写：字段名、类型、枚举、嵌套与附加属性限制全部保留，`check` 递归校验。未提供时默认必需字段：

| 字段 | 含义 |
|---|---|
| `case_id` | 与输入一致 |
| `status` | `complete` / `partial`；partial 不能通过最终门禁 |
| `deck_pptx` | 适配后演示文件路径（相对 result.json 或绝对） |
| `fit_report` | 逐页适配报告路径（版式/字号/溢出/图表误差/模板 sha256/移除的锁定覆盖） |
| `slide_count` | 与实际页数一致 |
| `render` | `{status: rendered/unavailable, pdf, tool}`；rendered 必须指向真实非空导出文件 |
| `uncertainty` | 数组；渲染不可用、字体回退、图表格式限制逐项列出 |
| `change_log` | 数组；实际适配与修改记录 |

## 渲染与版本

- 预装工具清单见 `environment/resources.yaml`；`office-renderer` 的确切命令以运行时探测为准（`command -v office-renderer soffice libreoffice`）。
- 典型回退链：office-renderer → `soffice --headless --convert-to pdf --outdir /app/output <adapted.pptx>` → 均不可用时 `render.status: unavailable` 并在 uncertainty 声明。
- 导出后逐页核对：页数一致、字体未替换（font-discovery）、页脚/页码齐全、图片未丢未裁、备注未错位；命令、工具与偏差写入 change_log。
- fit-report 中的模板部件 sha256 与输出 sha256 支持他人独立复跑比对；重复 fit 字节级一致。

## 提交前自查

1. inspect 确认版式/占位符/锁定元素；spec 覆盖全部页。
2. 模板部件逐字节一致；无外来版式；无锁定元素页面级覆盖。
3. 字号在阶梯内、层级正确、固定版心无溢出；图表等比。
4. 数字溯源、备注齐全；check 全绿。
5. rendered 声明有真实文件；partial 不冒充 complete。
6. 无凭据、无虚构基准分数、无预写正式案例答案。
