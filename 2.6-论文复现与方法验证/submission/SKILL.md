---
name: repro-tolerance-verify
description: Verify candidate numerical methods from a paper bundle with pre-declared tolerances, tamper-evident plan/run/compare hashes, real subprocess execution, metric-level within/deviation/missing/failed classification, cause attribution and missing-material honesty. Use for 论文复现、方法验证、参数验算、指标对比、容差核验、差异归因、复现报告, and tasks providing /input/case.json with runnable method scripts and requiring /app/output/result.json.
---

# 论文复现与方法验证：事前容差 + 真实运行 + 防篡改对比

## 目标与边界

本版选定"参数/代码/指标验算与差异归因"子场景：实际运行包内候选数值方法，核对原始来源、实际环境与**事前声明**的容差。组织方合成试验不是原作者代码、物理实验或全量基准复现；缺失的原始数据/仓库显式登记，不冒充完整复现。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md`、`environment/resources.yaml`，确认候选方法脚本、声明指标与来源文本的实际路径。
2. 每条论文指标声明必须有逐字 source quote + 定位；容差必须在运行**之前**写入 plan 并哈希锁定。运行后放宽容差、改动方法文件都会被 compare 拒绝。
3. 必须真实执行候选脚本（subprocess），不得预写运行结果；失败、超时、无输出如实记录。
4. 每个 deviation/metric_missing/execution_failed 必须有归因条目（environment/data/implementation/underspecified/execution_failure + 解释 + 证据）。
5. 存在任何非 within_tolerance 条目时结果不得标 complete；缺失材料必须出现在结果中。
6. `/app/output/result.json` 含正确 `case_id` 与案例 `output_contract` 全部字段；中间文件在 `/app/work`；尽早保存诚实部分结果。

## 执行流程

### 1. 制定复现计划（事前）

整理 case：methods（method_id、entry 脚本相对路径、args、claimed_metrics[{metric, value, source_locator, quote}]、tolerance{kind: absolute|relative, value ≥ 0}）、materials（provided/missing）、source_text（逐字论文文本）。

```bash
python3 /skills/weekly-skill/scripts/repro.py plan --case /input/case.json --case-dir /input --out /app/work/plan.json
```

脚本校验引文逐字、容差合法、入口存在，记录每个方法文件 sha256 与环境快照（Python/平台），生成 plan_hash。格式见 [workflow.md](references/workflow.md)。

### 2. 真实运行

```bash
python3 /skills/weekly-skill/scripts/repro.py run --plan /app/work/plan.json --case-dir /input --out /app/work/run.json --timeout 120
```

执行契约：方法脚本向 stdout 打印含 `metrics` 对象的 JSON 行，成功退出码 0。run.json 记录 plan_hash、每方法退出码、metrics、stdout/stderr 尾部、运行时文件哈希。

### 3. 容差对比

```bash
python3 /skills/weekly-skill/scripts/repro.py compare --plan /app/work/plan.json --run /app/work/run.json --out /app/work/comparison.json --case-dir /input
```

重算 plan_hash 与方法文件哈希，任何运行后篡改即拒绝。逐指标分类：within_tolerance / deviation（absolute 用绝对差，relative 用相对差）/ metric_missing / execution_failed，全部带 claimed/observed/deviation/tolerance 可复算。

### 4. 差异归因（attribution.json）

对每个非 within 条目写 `{method_id, metric, cause_kind, explanation, evidence}`。归因要具体到参数默认值、数据版本、环境差异或论文描述不足；无法确定时写 underspecified 并说明缺什么。

### 5. 门禁与结果

```bash
python3 /skills/weekly-skill/scripts/repro.py check --plan /app/work/plan.json --run /app/work/run.json --comparison /app/work/comparison.json --result /app/output/result.json --attribution /app/work/attribution.json
```

拒绝：哈希不一致、漏指标、重复条目、非 within 缺归因、有偏差却标 complete、缺失材料未登记、契约缺字段。result.json 组装：材料清单（含 missing）、环境快照、参数取值依据（论文明确/代码推断/自行设定三分）、对比表、归因、分级结论（可复现/部分复现/不可复现）与 uncertainty。

## 异常处理

| 情况 | 处理 |
|---|---|
| 脚本崩溃/超时 | execution_failed + 真实 stderr/超时记录 + 归因 |
| 脚本不输出指标 | metric_missing，不得视为通过 |
| 原始仓库/数据缺失 | materials 登记 missing，结论降级为部分验算 |
| 依赖冲突 | 记录实际环境差异，归因 environment |
| 论文描述不足 | 归因 underspecified，列出缺失参数 |
| 空方法集 | 合法空对比 + 诚实状态 |

## 资源

- `scripts/repro.py`：plan / run / compare / check，Python 3.9+ 标准库。
- `references/workflow.md`：case 格式、执行契约、容差与归因口径。
- `references/minimal-example.md`：合成最小示例（非正式答案）。
