# 使用说明：数值出处对照工作台（个人科研插件）

## 插件形态与运行环境

- 形态：Skill（`SKILL.md`）+ Python3 标准库脚本（`scripts/ledger.py`）构成的科研工作台插件。
- 依赖：Python 3.9+ 标准库；无第三方包、无网络访问、无个人文件依赖。
- 本地验证环境：macOS（arm64），Python 3.9.6。
- 科学空间桌面客户端版本：本提交包在本地以脚本方式完成全部验证，
  尚未在桌面客户端内实测安装；路演前请按《玻尔科学空间自定义插件使用指南》
  与兼容清单在实测客户端完成安装，并把实测版本号补记到运行记录中。
  本插件只使用 Skill 入口与本地 python3 脚本，不依赖客户端专有接口。

## 安装与调用入口

1. 源码形态：把本目录（`SKILL.md`、`scripts/`、`references/`、`sample/`）
   作为自定义 Skill 导入科学空间插件目录；提交 ZIP 时按指南从客户端导出
   插件 ZIP 或打包源码。本仓库内交付的是 UTF-8 文本源码包，不含二进制安装包。
2. 调用入口：在科学空间新建本地任务，加载本 Skill 后按 `SKILL.md` 的流程调用；
   也可以直接在终端用 `python3 scripts/ledger.py <子命令>` 运行（样例见下）。
3. 子命令：`init`（盘点来源）→ `confirm`（确认全集）→ `build`（校验并生成对照表）
   → `trace`（写作时回原文）→ `check`（交付前复核）。

## 用随包样例跑完任务并核对结果

样例为合成脱敏数据（`sample/sources.json`、`sample/entries.json`），
不代表真实论文或实测数据。在 `submission/sample/` 目录下执行：

```bash
python3 ../scripts/ledger.py init --sources sources.json --out run --actor demo-owner
python3 ../scripts/ledger.py confirm --workspace run --actor demo-owner
python3 ../scripts/ledger.py build --workspace run --entries entries.json --actor demo-owner
python3 ../scripts/ledger.py trace --workspace run --entry E2
python3 ../scripts/ledger.py check --workspace run
```

核对位置与预期：

- `sample/run/comparison.json`：3 个变量组、5 条记录；
  `Pb_concentration` 组中 E2（0.004 mg/mL）换算为 4 mg/L 排在 E1（12.5 mg/L）之前；
  `Zn_concentration` 组中 E3 = 0.088 mg/L、E4 = 0.12 mg/L。
- `sample/run/trace-E2.json`：返回 S2 原文全文与引文字符偏移，可回原处核对。
- `sample/run/check.json`：`status=checked`，entry_count=5，source_count=3。
- `sample/run/audit.jsonl`：init/confirm/build 三条哈希链留痕。
- `sample/run/` 内产物是随包真实本地运行记录（生成机器路径见文件内字段），
  重跑上述命令会得到内容一致的结果（审计追加新行）。

回归测试（合成正例+负例，17 组）：

```bash
python3 ../tests/regression.py
```

## 复用与来源声明

本插件为原创开发，未复用已有参赛作品的代码。选题动机来自题面所述
「综述引用数值需反复翻原文」的普遍困难；单位换算与证据绑定规则为本作品自行设计。

## 限制

- 只处理已摘录文本，不做联网检索或 PDF 解析。
- 换算仅支持线性单位；科学计数法、千分位、带偏移单位不支持（见 references/value-rules.md）。
- 脚本验证证据绑定与结构，不能验证摘录是否真实来自所读文献；来源真伪由研究者负责。
