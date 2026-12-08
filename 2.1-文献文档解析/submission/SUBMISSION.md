# 好任务

科研 PDF 解析的失败往往不是"读不到字"，而是读到的顺序和归属不可信：双栏串栏把相邻段落拼成一句、页眉页脚混进正文、表格单元格归属错乱、公式上下标失真，且结果无法指回原文页码与区块。后续翻译、问答、知识提取全部建立在这些错误之上。本题值得做，是因为"提得全、排得对、拆得清、核得回"是所有文献下游任务的地基。

# 好作品

交付 `pdf-structure-parse` Skill：运行时用预装 `pdf-text-tool`（路径以 environment/resources.yaml 为准）对真实 PDF 提取带边界框的行级文本，`scripts/pdfparse.py order` 以确定性的版面算法重建阅读顺序——页眉页脚按跨页重复带检测隔离、通栏分带、双栏左先右后、按行距与缩进切段，产出带 page/column/bbox/kind 的 blocks。Agent 对照渲染页面组装 sections/tables/equations/figures/unreadable 结构后，`check` 子命令强制：全量块覆盖（每块恰好认领一次）、题注引文逐字可定位、页码一致、公式缺 LaTeX 拒绝、unreadable 或 degraded 不得标 complete、输出契约字段核验。扫描件走 pdf-render-tool + ocr-tool 回退；无坐标、加密、损坏各有诚实降级路径，不预置任何提取答案层。

# 好效果

本地仅用合成版面样例做了回归验证（tests/regression.py，python3 直接运行）：双栏阅读顺序正确、通栏标题前置、页眉页脚隔离、重复运行字节一致；负例全部被拒绝——越界 bbox、伪造题注引文、漏块、重复认领、未知块、错误页码、unreadable 却标 complete、degraded 标 complete、空输入诚实通过。这些检查证明的是工具门禁可靠，不是正式案例成绩；正式三案例与基础 Agent 对照由平台统一运行，本提交不包含任何隐藏测试分数或预写答案。GitHub 公开链接将在正式提交时补充。
