# 好任务

复现验算最常见的作弊式失败是"事后调容差"：结果对不上就把容差放宽、把缺失指标当通过、把合成试验说成原作者代码复现；失败则被静默跳过。本题值得做，是因为只有事前声明容差、真实运行、防篡改对比和具体归因，才能让"对得上/对不上"成为可复核的结论而不是口头声明。

# 好作品

交付 `repro-tolerance-verify` Skill：`scripts/repro.py plan` 在运行前校验每条指标声明的逐字出处、锁定容差并哈希方法文件与环境快照；`run` 用 subprocess 真实执行候选脚本（stdout JSON metrics 契约），崩溃/超时/无输出如实记录；`compare` 重算 plan 与文件哈希，运行后放宽容差或改脚本一律拒绝，逐指标分类 within_tolerance/deviation/metric_missing/execution_failed 并落盘可复算中间值；`check` 强制每个非通过条目有具体归因（environment/data/implementation/underspecified/execution_failure）、缺失材料必须登记、存在偏差不得标 complete。明确边界：这是组织方合成试验的参数/代码/指标验算，不冒充原作者代码或全量基准复现。

# 好效果

本地合成回归（tests/regression.py，python3 直接运行，13 组）全部通过：真实执行三个候选脚本（成功/偏差/崩溃）分类正确、对比字节一致；负例全部被拒——事后放宽容差、运行后改方法文件、伪造指标引文、负容差、缺失入口、漏指标归因、缺失材料未登记、有偏差标 complete；metric_missing 绝不冒充通过；空方法集诚实通过。这些只证明流程门禁可靠；正式三案例与基础 Agent 对照由平台运行，本提交不含隐藏测试分数或预写答案。GitHub 公开链接将在正式提交时补充。
