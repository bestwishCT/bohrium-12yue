# 运行与输出契约

## 路径

- 输入：`/input/case.json`、`/input/task.md` 及真实关联材料；以实际文件为事实依据。
- 中间：`/app/work/ppt/`（inventory、outline、deck、证据映射、构建报告）。
- 交付：`/app/output/`（result.json、deck.pptx、deck.evidence-map.json、导出 PDF/PNG、渲染与修改记录）。

## result.json

案例提供 `output_contract`（JSON Schema）时严格照写：字段名、类型、枚举、嵌套与附加属性限制全部保留，`check` 递归校验。未提供时默认必需字段：

| 字段 | 含义 |
|---|---|
| `case_id` | 与输入一致 |
| `status` | `complete` / `partial`；partial 不能通过最终门禁 |
| `deck_pptx` | 可编辑演示文件路径（相对 result.json 或绝对） |
| `evidence_map` | 页级证据映射文件路径 |
| `slide_count` | 与实际页数一致 |
| `render` | `{status: rendered/unavailable, pdf, tool}`；rendered 必须指向真实非空导出文件 |
| `uncertainty` | 数组；渲染不可用、材料缺失、无法判断逐项列出 |
| `change_log` | 数组；实际修改与版本记录 |

## 渲染与版本

- 预装工具清单见 `environment/resources.yaml`；`office-renderer` 的确切命令以运行时探测为准（`command -v office-renderer soffice libreoffice`）。
- 典型回退链：office-renderer → `soffice --headless --convert-to pdf --outdir /app/output <deck.pptx>` → 均不可用时 `render.status: unavailable` 并在 uncertainty 声明。
- 导出后核对：页数一致、字体未替换（可用 font-discovery）、无文字溢出、备注未错位；把命令、工具版本与核对结果写入 change_log。
- 不伪造软件状态：没有真实导出就不能写 rendered。

## 提交前自查

1. extract 的 source_index 覆盖论文全部章节/图/表；空材料走诚实部分结果。
2. 必需角色页齐全，页数 ≤ 上限，页序可讲。
3. 每页证据逐字可回溯，数字全部溯源，示意图未当数据。
4. 备注不复制页面文字。
5. check 全绿；rendered 声明有真实文件；partial 不冒充 complete。
6. 无凭据、无虚构基准分数、无预写正式案例答案。
