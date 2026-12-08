---
name: dual-screening-reconcile
description: Collaboration plugin for two researchers independently screening the same literature batch. Each member records keep/exclude decisions with reasons and verbatim abstract quotes on their own sheet; the plugin merges by record id, lists only disagreements with both positions and the shared abstract, and stores the discussed final decision under the record with a lock. Use for 双人筛选对账、文献筛选分歧、协作纳排、screening reconciliation、disagreement queue、co-review merge, and local tasks where collaborators hand over a workspace directory. Roster permissions, sheet ownership, record locks, hash-chain audit and fail-rollback are enforced by scripts/collab.py.
---

# 科研协作插件：双人独立筛选对账

## 目标

解决课题组协作中的具体困难：两人独立筛同一批文献后，要逐行对表找出分歧，
再回文献库翻摘要讨论；讨论结论散落在聊天记录里，事后无法核对谁在何时定了什么。
本插件按文献编号合并两份独立决定，只列出意见不同的文章，附双方理由与共享摘要；
讨论后的最终决定记录在该文献下并锁定，全程留痕。

适用于玻尔科学空间桌面客户端的本地任务，材料通过工作目录文件交接。
插件形态为 Skill + Python3 标准库脚本，安装与调用入口见 [README.md](README.md)。

## 不可违反的约定（权限与锁定）

1. 只有名册成员可操作；`submit` 只能写本人决定表，禁止代写他人（`--member` 必须等于 `--actor`）。
2. 共享候选集与名册在 `init` 后只读；任何改动都会被 `check` 的摘要比对发现。
3. 每位评审必须对每篇候选各写一次决定（keep/exclude），附非空理由与
   共享摘要中逐字出现的引文；漏项、重复、未知编号一律拒绝。
4. `resolve` 把最终决定记在文献下并锁定该条：锁定后成员不得改动该条立场，
   任何人不得重复 resolve；只有锁的创建者可 `unlock` 重议，且必须写明理由。
5. 缺交时 merge 诚实报告 missing 成员与待定文献，不补造任何一方的决定。
6. 每次成功写操作追加哈希链审计（操作留痕）；校验失败不写任何文件（失败回退）。

## 执行流程

`<skill>` 指本 Skill 安装目录，`WORK` 指协作工作目录。脚本仅依赖 Python 3.9+ 标准库。

### 1. 建立协作工作区（协调者）

准备 `project.json`：`project_id`、`members`（member_id + role: reviewer/coordinator，
至少一名 reviewer）、`candidates`（record_id + title + abstract，可为空）。

```bash
python3 <skill>/scripts/collab.py init --project project.json --out WORK --actor 协调者
```

把 `WORK` 目录（或其中的 project.json）交给两位评审；候选集此后只读。

### 2. 各自独立提交决定（每位评审）

各自阅读原文摘要，填写本人 `decisions.json`（全量覆盖，字段见约定 3），然后：

```bash
python3 <skill>/scripts/collab.py submit --workspace WORK --actor alice --decisions alice-decisions.json
```

决定表存于 `WORK/sheets/<成员>.json`。更新自己的表可重复 submit；
涉及已锁定文献的改动会被拒绝。

### 3. 合并分歧（任一成员）

```bash
python3 <skill>/scripts/collab.py merge --workspace WORK --actor carol
```

生成 `WORK/merge-report.json`：一致列表、分歧列表（每条附共享摘要与双方
决定/理由/引文）、缺交成员与待定文献。讨论只需要过分歧列表。

### 4. 记录讨论结论并锁定

双方对照摘要与理由讨论后，由任一成员把最终决定记在该文献下：

```bash
python3 <skill>/scripts/collab.py resolve --workspace WORK --actor carol \
  --record R2 --decision exclude --reason "讨论后认定居住区暴露不在范围内"
```

需要重议时，仅锁创建者可解锁：

```bash
python3 <skill>/scripts/collab.py unlock --workspace WORK --actor carol --record R2 --reason "重新讨论暴露定义"
```

resolve/unlock 后重跑 merge 刷新报告。

### 5. 交接与复核

把整个 `WORK` 目录打包交给下一位成员；接收方先运行：

```bash
python3 <skill>/scripts/collab.py check --workspace WORK --project project.json
```

复核：共享集与名册未变、决定表与摘要绑定、锁定立场未被改动、最终决定合法、
审计哈希链完整、合并报告与最后一次审计一致。失败会列出具体错误；
修复真实问题后重跑，不要手工编辑 state、决定表或审计。

## 异常处理

| 情况 | 处理 |
|---|---|
| 候选集为空 | 合法空协作交付：空表可提交，merge 报告 complete 且计数为 0 |
| 一方缺交 | merge 报 incomplete 与 missing 成员；resolve 被拒，不补造决定 |
| 越权操作 | 非成员、代写他人、改锁定条目、非创建者解锁：一律拒绝并留痕于错误输出 |
| 引文/理由缺失或不逐字 | 拒绝该次 submit，回到摘要重新摘录 |
| 文件被手工篡改 | check 报摘要/哈希链不符；以最后一次合法审计为准恢复或重建 |
| 坏路径/坏 JSON | 拒绝并给出具体文件错误 |

## 适用范围与限制

- 面向先后处理材料的文件交接协作；不做实时同步、多人并发写或身份认证
  （actor 为声明身份，适用于互信课题组；详见 references/collab-rules.md）。
- 资源：`scripts/collab.py`（init/submit/merge/resolve/unlock/check）、
  `references/collab-rules.md`（角色、锁定与交接协议）、
  `sample/`（合成样例与真实本地运行产物）。
