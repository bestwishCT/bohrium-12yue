# 好任务

多篇论文比较的常见失败是"各写各的"：字段口径不统一、单元格取值来自没标注的那篇、未报告被悄悄填成默认值、不同染料/数据集/指标口径被池化成一个定量结论、冲突只说"结果不同"而无归因。这样的比较表无法复核，也无法支撑决策。本题值得做，是因为对齐、逐格证据与可比性门禁是跨文档结论可信的前提。

# 好作品

交付 `cross-paper-comparison-matrix` Skill：按组织方修订 v2 读取 `/input/comparison-workorder.json` 与全部语料，`scripts/compare.py init` 生成 field × document 全量矩阵模板；逐格抽取绑定精确 source_document_id + paragraph_id 的逐字引文，值必须出现在自己的引文中、数值必须带单位；`check` 强制六维可比性（task/metric/units/material/pollutant/budget）——任一维不可比即禁止 quantitative 池化，只能 qualitative 或可比子集，且不可比与未报告条件必须带证据保留；冲突必须逐篇证据+具体归因；多篇输入没有任何比较组/冲突直接拒绝（单篇综述不满足本题）。

# 好效果

本地合成回归（tests/regression.py，python3 直接运行，16 组）全部通过：对齐的两篇定量比较通过；负例全部被拒——跨文档坏指针、伪造引文、unreported 造值、漏格、值与引文矛盾、数值缺单位、不可比仍定量合并、不可比维丢证据、单篇冒充比较、伪造可比性证据、冲突缺逐篇证据、unreported_count 不符、多篇无比较、契约缺字段；空语料诚实通过；模板重复生成字节一致。这些只证明门禁可靠；正式三案例与基础 Agent 对照由平台运行，本提交不含隐藏测试分数或预写答案。GitHub 公开链接将在正式提交时补充。
