---
name: value-provenance-workbench
description: Personal research workbench plugin that extracts reported numeric values from literature excerpts into a provenance ledger with verbatim quotes, units, locators and deterministic unit normalization, so every comparison-table cell can be traced back to the exact original passage while writing. Use for 数值出处核对、综述比较表、单位换算、引用数值回原文、research value ledger、unit-aware comparison tables, and local tasks where reported numbers must stay bound to their source evidence. Read-only evidence protection, workspace-scoped writes, hash-chain audit and fail-rollback are enforced by scripts/ledger.py.
---

# 个人科研插件：数值出处对照工作台

## 目标

解决综述与比较写作中的具体困难：从论文表格抄数值时，单位和出处常常丢失，
不同单位（mg/L 与 µg/mL）被直接比较，写作时每个数值都要重新翻原文核对。
本插件把「数值 + 单位 + 逐字引文 + 定位」绑定存入对照表，写作时按条目一键回到原文。

适用于玻尔科学空间桌面客户端的本地任务。插件形态为 Skill + Python3 标准库脚本，
安装与调用入口见 [README.md](README.md)。

## 不可违反的约定

1. 来源摘录是只读证据。任何命令不得覆盖来源文件、盘点文件或审计文件；
   脚本会拒绝此类输出路径，`check` 用 SHA-256 摘要发现证据被改动。
2. 每条记录必须含：`entry_id`、`source_id`、`variable`、数值 `value`、`unit`、
   `locator`（表/行/列或段落定位）、`quote`（来源原文中逐字出现的连续片段）。
3. 数值必须在引文中以独立数字逐字出现（允许小数尾随零）；单位必须在引文中出现。
   不得凭记忆或推算填写引文。
4. 换算只使用 [value-rules.md](references/value-rules.md) 注册的线性单位因子；
   同一变量混量纲时显式标记不可比，不静默排序。
5. 校验失败时不写任何输出、不追加审计；旧产物保持原样（失败回退）。
6. 每次成功写操作追加一条哈希链审计记录（操作留痕）；不得手工编辑审计或盘点。

## 执行流程

以下命令中 `<skill>` 指本 Skill 安装目录，`WORK` 指本次任务的工作目录
（如 `./value-work`）。脚本仅依赖 Python 3.9+ 标准库，无网络访问。

### 1. 准备来源摘录

把实际读到的原文片段整理为 `sources.json`：

```json
{"project_id": "my-review", "sources": [
  {"source_id": "S1", "title": "文献标题", "text": "含数值的原文连续摘录……"}
]}
```

摘录必须来自真实阅读；未读到的部分不要补造。

### 2. 盘点并确认全集

```bash
python3 <skill>/scripts/ledger.py init --sources sources.json --out WORK --actor 研究者标识
```

逐条核对 `WORK/inventory.json` 的 `source_count`、每条 `source_id` 与摘要
是否就是本次要用的来源全集，然后确认：

```bash
python3 <skill>/scripts/ledger.py confirm --workspace WORK --actor 研究者标识
```

未确认的盘点会阻止 `build`。

### 3. 逐条记录数值

阅读原文，把每个要比较的数值写成 `entries.json` 的一条记录（字段见约定 2）。
`quote` 必须包含该数值与单位的原文写法；`locator` 写到表号、行列或段落。

```bash
python3 <skill>/scripts/ledger.py build --workspace WORK --entries entries.json --actor 研究者标识
```

脚本逐条校验：引文逐字、数值独立出现、单位已知且在引文中、定位非空、
ID 唯一、来源存在。全部通过后生成 `WORK/comparison.json`：
按变量分组，统一换算到规范单位，确定性排序（规范值升序，同值按 entry_id）。

### 4. 写作时回原文核对

```bash
python3 <skill>/scripts/ledger.py trace --workspace WORK --entry E2
```

返回该条的原文全文、引文在原文中的字符偏移、定位与换算明细，
可直接回到原处核对，不需要重新翻文献。

### 5. 交付前复核

```bash
python3 <skill>/scripts/ledger.py check --workspace WORK
```

复核：来源摘要未变、盘点未被绕过、逐条记录合法、换算可重算、
对照表与最后一次审计的 build 输出一致、审计哈希链完整。
任何一项失败都会列出具体错误；修复真实问题后重跑，不要绕过校验。

## 异常处理

| 情况 | 处理 |
|---|---|
| 来源或记录为空 | 生成合法空对照表并写明 uncertainty，不制造数值 |
| 引文/数值/单位对不上 | 拒绝该次 build，回到原文重新摘录 |
| 同一变量混量纲 | 标记 `comparable=false` 与原因，人工裁定后再比较 |
| 来源文件被改动 | check/trace 报摘要不符；重新 init + confirm，不改证据迁就脚本 |
| 输出路径越界或覆盖只读输入 | 直接拒绝 |
| 单位不在注册表 | 拒绝；按 value-rules.md 扩展注册表并同步测试，不临时造因子 |

## 适用范围与限制

- 只处理已摘录到 `sources.json` 的文本；不做联网检索、PDF 解析或全文翻译。
- 换算仅支持线性单位（质量、体积、长度、时间、物质的量、质量浓度）；
  带偏移单位（摄氏度等）、科学计数法与千分位写法不在支持范围，见 value-rules.md。
- 资源：`scripts/ledger.py`（init/confirm/build/trace/check）、
  `references/value-rules.md`（单位与证据规则）、
  `references/permissions-and-audit.md`（权限、留痕与回退）、
  `sample/`（合成样例与真实本地运行产物）。
