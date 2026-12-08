# 运行与输出契约

## 路径

- 输入：`/input/case.json`、`/input/task.md` 及真实关联材料；以实际文件为事实依据。
- 中间：`/app/work/`（sources.json、plan.json、v1.pptx…vN.pptx、ops、changes 日志、diff）。
- 交付：`/app/output/`（result.json、deck.pptx 交付版、evidence-map、导出 PDF/PNG、版本与修改记录）。

## result.json

案例提供 `output_contract`（JSON Schema）时严格照写：字段名、类型、枚举、嵌套与附加属性限制全部保留，`check` 递归校验。未提供时默认必需字段：

| 字段 | 含义 |
|---|---|
| `case_id` | 与输入一致 |
| `status` | `complete` / `partial`；partial 不能通过最终门禁 |
| `deck_pptx` | 交付版演示文件路径（相对 result.json 或绝对） |
| `evidence_map` | 页级证据映射文件路径 |
| `slide_count` | 与实际页数一致 |
| `render` | `{status: rendered/unavailable, pdf, tool}`；rendered 必须指向真实非空导出文件 |
| `uncertainty` | 数组；渲染不可用、材料缺失、无法判断逐项列出 |
| `change_log` | 数组；逐轮编辑理由、before/after 摘要与版本指认 |

## 渲染与版本

- 预装工具清单见 `environment/resources.yaml`；`office-renderer` 的确切命令以运行时探测为准（`command -v office-renderer soffice libreoffice`）。
- 典型回退链：office-renderer → `soffice --headless --convert-to pdf --outdir /app/output <deck.pptx>` → 均不可用时 `render.status: unavailable` 并在 uncertainty 声明。
- 导出后核对：页数一致、字体未替换（可用 font-discovery）、文字未溢出、图片未裁、备注未错位；命令与核对结果写入 change_log。
- 版本链：v1 由 generate 产生并带 manifest；每轮 edit 产生新文件与日志；diff 逐页比对；交付版在 change_log 中明确指认。不伪造软件状态或导出件。

## 提交前自查

1. 计划必需角色齐全、页数合规、证据逐字、数字溯源。
2. 每轮编辑有 reason 与 before/after 日志；失败批次未产生半成品。
3. diff 中母版/版式/主题/媒体变化为空；check --baseline 全绿。
4. 交付版与 result.slide_count、render 声明一致；partial 不冒充 complete。
5. 无凭据、无虚构基准分数、无预写正式案例答案。
