---
name: research-library-ingest
description: Ingest a batch of research files into an organized library with content-hash deduplication, version chains, provenance-backed metadata, hash-verified copies, archive manifests and an auditable operation log. Use for 科研资料库、文件管理、批量入库、目录组织、元数据维护、版本管理、长期归档、duplicate downloads、renamed backups、permission-denied files, and tasks providing /input/case.json plus /input/task.md that require /app/output/result.json.
---

# 科研资料库与文件管理

## 目标

把一批真实科研文件按约定目录结构落库：每个文件有内容哈希、元数据及字段出处、按内容（而非文件名）判定的重复与版本关系、可复跑的操作日志和归档清单。不满足于给出整理建议；不静默跳过难处理文件；不覆盖任何已有内容。

## 不可违反的约定

1. 先读 `/input/case.json` 与 `/input/task.md`，再盘点实际材料目录。当前任务的目录约定、元数据字段、版本说明和 `output_contract` 优先于本 Skill 的通用默认值。
2. 对盘点出的每个文件各写一条处置（ingest/duplicate/skip），不得漏项；无权限、超大、损坏文件必须如实记录原因，不得写成完成。
3. 重复与版本按内容哈希判断：同哈希=重复（保留一个规范副本，其余记别名）；同主题不同哈希才可能是版本，且必须写明差异说明。文件名只是线索，不是证据。
4. 元数据每个字段都要带出处（filename/content/sidecar/manual/missing）。`filename` 出处的证据必须逐字出现在原相对路径中；缺失字段用 `source=missing, value=null`，不得编造作者、年份、项目号、仪器型号。
5. 目标路径必须是库内相对路径；禁止 `..`、绝对路径、盘符与反斜杠。已存在且内容不同的目标一律拒绝，不覆盖。
6. `/app/output/result.json` 必须含正确 `case_id` 和原 `output_contract` 的全部字段，保持字段名、类型、枚举与嵌套结构。中间文件放 `/app/work`，最终结果放 `/app/output`，尽早保存诚实的部分结果。

## 执行流程

### 1. 盘点输入

确认材料根目录（来自 task.md/case.json 的实际路径）后运行：

```bash
python3 /skills/weekly-skill/scripts/library.py scan --root <材料根目录> --out /app/work/library --case /input/case.json
```

脚本仅依赖 Python 3.9+ 标准库，确定性输出（无时间戳、无网络）。生成 `/app/work/library/inventory.json`：每个文件的 `file_id`、相对路径、大小、sha256、mtime、可读性、错误原因、内容重复组 `D###` 和版本候选组 `V###`（按去掉 v2/final/副本/备份/日期等后缀的词干启发式，仅是候选）。

逐条核对 inventory 与实际目录树（含隐藏失败：walk 错误单独记录）。核对无误后把 `scan_verified` 改为 `true`；未确认的盘点会被 `apply` 拒绝。超大文件用 `--max-bytes` 显式声明上限（必须 >0），超限文件按不可读处理并记录。

### 2. 先保存可恢复的部分结果

按当前案例 `output_contract` 创建 `/app/output/result.json` 骨架：正确 `case_id`、契约允许的部分状态、已完成字段和“尚待处置”的限制。之后每完成一批就更新。

### 3. 制定处置计划

阅读 [organization-rules.md](references/organization-rules.md)，编写 `/app/work/library/plan.json`（结构见该文档与最小示例）。对每个文件：

- `ingest`：给出库内 `target_path`（按任务目录模板，如 项目/年份/数据类型/文件名）和带出处的 `metadata`。
- `duplicate`：`canonical_file_id` 指向同哈希且被 ingest 的规范文件；不复制内容，只记别名。
- `skip`：写明 `skip_reason`（无权限、损坏、超出任务范围等真实原因）。
- 版本关系：`version_of` 指向被替代文件 + `version_note` 写明差异；禁止自指、循环、同哈希伪版本。

### 4. 执行落库

```bash
python3 /skills/weekly-skill/scripts/library.py apply --inventory /app/work/library/inventory.json --plan /app/work/library/plan.json --dest <资料库目录> --out /app/work/library/log.json
```

校验失败（漏项、坏路径、目标冲突、覆盖风险、编造证据、伪版本等）会整体拒绝且不执行任何复制。执行时逐文件复制并复算哈希：哈希一致记 `copied`；目标已存在且同哈希记 `already_present`（幂等重跑）；复制后哈希不符删除坏副本并记 `failed`。日志含每条 before/after 哈希与计划文件哈希，他人可复跑核对。源文件保持原位不动。

### 5. 归档清单与完整性校验

```bash
python3 /skills/weekly-skill/scripts/library.py manifest --root <资料库目录> --out /app/work/library/manifest.json
python3 /skills/weekly-skill/scripts/library.py verify --manifest /app/work/library/manifest.json --root <资料库目录>
```

`verify` 重算全部哈希，报告 missing/hash_mismatch（退出码 1）与 extra 警告。交接时把 manifest 与 log 一并放入 `/app/output`（若契约允许附属文件）。

### 6. 映射到原输出契约并独立复核

把 inventory+log+manifest 映射进 `/app/output/result.json`：全量文件清单（含 file_id、原路径、哈希、处置、目标路径）、元数据及出处、重复组与版本链、跳过/失败与恢复方式、运行状态与不确定性。再运行：

```bash
python3 /skills/weekly-skill/scripts/library.py check --inventory /app/work/library/inventory.json --log /app/work/library/log.json --result /app/output/result.json
```

`check` 会重验：盘点已确认、日志全量覆盖、每个已落库文件的当前哈希仍与源一致、递归 JSON Schema、结果对每个输入文件可追溯、日志有失败时不得声称 complete。有警告必须人工补核，不得把警告解释为全部语义已机器证明。逐项对照 [runtime-and-output.md](references/runtime-and-output.md)。

## 异常处理

| 情况 | 处理 |
|---|---|
| 输入目录为空 | 合法空清单，状态诚实，不制造文件 |
| 无权限/损坏/超大文件 | scan 记录真实错误；plan 中 skip 并写原因；不得 ingest |
| 同名不同内容 | 内容哈希不同即不同文件；目标冲突整体拒绝，改路径后重跑 |
| 同内容不同名 | duplicate 别名指向规范副本，不重复占存储 |
| 目标已存在同内容 | already_present，幂等；不同内容一律拒绝覆盖 |
| 复制后哈希不符 | 删除坏副本，记 failed；结果不得标 complete |
| 中途预算不足 | 保留已校验部分结果、未处置 file_id 与限制，不冒充完整 |

## 适用范围与资源

适用于有限批次科研文件的入库、去重、版本链、元数据与归档复核；不做全文语义解析、不声称覆盖网盘级断点续传协议，也不删除源文件。

- Python 3.9+，无第三方依赖、网络访问或个人文件依赖。
- `scripts/library.py`：scan/apply/manifest/verify/check 五个子命令。
- `references/organization-rules.md`：目录模板、plan 结构、字段出处与版本判定规则。
- `references/runtime-and-output.md`：路径、状态与契约核验清单。
- `references/minimal-example.md`：明确标注为合成示意的最小输入、调用与输出，非正式答案。
