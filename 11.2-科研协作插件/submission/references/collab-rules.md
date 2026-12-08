# 协作规则：角色、锁定与文件交接

## 角色与权限

| 角色 | 权限 |
|---|---|
| reviewer | 提交/更新本人决定表；参与 merge；可 resolve/unlock（锁创建者） |
| coordinator | 同 reviewer；通常负责 init 与交接 |

- actor 必须在名册中；名册在 init 后只读。
- submit 的目标表只能是本人（禁止 `--member` 代写）。
- 任何成员都可发起 merge 与 resolve；resolve 前所有 reviewer 必须已提交。
- unlock 仅限锁的创建者，且必须写明理由。

## 决定表契约

每位 reviewer 的决定表必须全量覆盖候选集，每条含：

- `record_id`：候选编号，唯一、不得未知。
- `decision`：`keep` 或 `exclude`。
- `reason`：非空，写明纳排依据。
- `quote`：共享摘要中逐字出现的连续片段，作为证据。

缺项、重复、非法枚举、空理由、非逐字引文都会被拒绝；
失败不写任何文件，旧表保持原样。

## 合并语义

- 按 record_id 对齐；只有所有 reviewer 都提交且决定不一致的文献进入分歧列表。
- 分歧条目附共享标题、摘要与各方决定/理由/引文，讨论无需再翻文献库。
- 一致文献只列编号；缺交时报告 `incomplete`、missing 成员与待定编号，不补造决定。
- 报告含当前 finals（已锁定的最终决定）；resolve/unlock 后应重跑 merge。

## 锁定范围

resolve 成功后该文献锁定，范围为「最终决定 + 各 reviewer 在该条的立场」：

- 锁定快照保存每位 reviewer 该条立场的摘要；submit 改动锁定条目即拒绝。
- 未改动锁定条目的整表重交允许（摘要相同）。
- 重复 resolve 拒绝；须先由锁创建者 unlock（留痕），再重新讨论与 resolve。
- 共享候选集与名册始终只读；state、决定表、审计、报告的任何手工篡改
  都会被 check 的摘要与哈希链比对发现。

## 操作留痕

`WORK/audit.jsonl` 为 append-only 哈希链：每条含 seq、action、actor、
相关摘要、prev_hash 与 entry_hash。覆盖 init/submit/merge/resolve/unlock。
改动任何历史行都会导致链校验失败。为保证确定性使用序号而非墙钟时间；
需要时间戳时由客户端任务日志或交接记录补充。

## 文件交接协议

1. 协调者 init 后，把 project.json（或整个 WORK）交给评审。
2. 评审在本地 WORK 上 submit 自己的表；先后交接时打包整个 WORK 目录
   （含 state.json、sheets/、audit.jsonl、merge-report.json）。
3. 接收方先 check 再工作；check 通过说明材料自上次审计以来未被篡改。
4. 跨设备共同更新同一份数据需要课题组共享服务（网盘同步目录等）；
   本插件不解决并发写冲突，约定同一时刻只有一人写 WORK。

## 限制（诚实声明）

- actor 是声明身份，不是密码学认证；适用于互信课题组，不适用于对抗环境。
- 无实时同步与并发控制；并发写同一 WORK 可能互相覆盖，须按交接协议串行。
- 插件验证证据绑定与流程合法性，不能替代双方对摘要内容的真实判断。
