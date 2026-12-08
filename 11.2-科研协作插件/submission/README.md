# 使用说明：双人独立筛选对账（科研协作插件）

## 插件形态与运行环境

- 形态：Skill（`SKILL.md`）+ Python3 标准库脚本（`scripts/collab.py`）构成的协作插件。
- 依赖：Python 3.9+ 标准库；无第三方包、无网络访问。
- 本地验证环境：macOS（arm64），Python 3.9.6。
- 科学空间桌面客户端版本：本提交包在本地以脚本方式完成全部验证，
  尚未在桌面客户端内实测安装；路演前请按《玻尔科学空间自定义插件使用指南》
  与兼容清单在实测客户端完成安装，并把实测版本号补记到运行记录中。
  本插件只使用 Skill 入口与本地 python3 脚本，不依赖客户端专有接口。

## 安装与调用入口

1. 源码形态：把本目录作为自定义 Skill 导入科学空间插件目录；提交 ZIP 时按指南
   从客户端导出插件 ZIP 或打包源码。本仓库内交付的是 UTF-8 文本源码包，不含二进制安装包。
2. 调用入口：科学空间本地任务加载本 Skill 后按 `SKILL.md` 流程调用；
   也可直接 `python3 scripts/collab.py <子命令>`。
3. 子命令：`init`（建工作区）→ `submit`（各自提交）→ `merge`（只列分歧）
   → `resolve`/`unlock`（记录讨论结论并锁定/重议）→ `check`（交接复核）。

## 材料怎样在成员之间交接

采用文件交接（题面所述「双方先后处理材料」方式）：

1. 协调者用 project.json 执行 init，得到工作目录 WORK（state.json、sheets/、audit.jsonl）。
2. 把 WORK（或 project.json）交给评审；每位评审 submit 本人决定表。
3. 先后交接时打包整个 WORK 目录发给下一位；接收方先 `check` 再工作。
   check 通过说明共享候选集、决定表与审计链自上次合法操作以来未被篡改。
4. 需要跨设备共同更新时，可把 WORK 放在课题组已有共享同步目录中，
   并约定同一时刻只有一人写入（见 references/collab-rules.md 的限制）。

## 用随包样例跑完任务并核对结果

样例为合成脱敏数据（3 名虚构成员、4 篇虚构文献），不代表真实合作者或论文。
在 `submission/sample/` 目录下执行：

```bash
python3 ../scripts/collab.py init --project project.json --out run --actor carol
python3 ../scripts/collab.py submit --workspace run --actor alice --decisions alice-decisions.json
python3 ../scripts/collab.py submit --workspace run --actor bob --decisions bob-decisions.json
python3 ../scripts/collab.py merge --workspace run --actor carol
python3 ../scripts/collab.py resolve --workspace run --actor carol --record R2 --decision exclude --reason "讨论后认定居住区绿地暴露不属于公园使用范围"
python3 ../scripts/collab.py resolve --workspace run --actor carol --record R4 --decision keep --reason "讨论后同意儿童绿地使用纳入第二个研究问题"
python3 ../scripts/collab.py merge --workspace run --actor carol
python3 ../scripts/collab.py check --workspace run
```

核对位置与预期：

- `sample/run/merge-report.json`：分歧恰为 R2、R4（各附双方决定/理由/引文与共享摘要），
  一致为 R1、R3；finals 含两条讨论结论。
- `sample/run/state.json`：R2、R4 已锁定，锁创建者为 carol。
- `sample/run/audit.jsonl`：init/submit×2/merge×2/resolve×2 共 7 条哈希链留痕。
- `sample/run/check.json`：`status=checked`，locked_records=2。
- 越权演示（应被拒绝，exit 1）：
  `submit --actor bob --member alice …`（代写）、
  `unlock --actor bob --record R2 …`（非锁创建者）、
  改动已锁定 R2 立场后再 submit。

回归测试（合成正例+负例，14 组）：

```bash
python3 ../tests/regression.py
```

## 复用与来源声明

本插件为原创开发，未复用已有参赛作品的代码。协作场景取自题面所述
「两人筛同一批文献」的真实研究环节（方法背景：Nature Cities 筛选方法，
https://www.nature.com/articles/s44284-023-00020-6）；对账、锁定与留痕机制为本作品自行设计。

## 限制

- actor 为声明身份，无密码学认证；适用于互信课题组。
- 文件交接为串行协作，无实时同步与并发写控制。
- 本提交包尚未包含真实合作者的试用产物；题面要求的「至少一位实际合作者」
  证据需在路演前补充，此处不以合成样例冒充。
