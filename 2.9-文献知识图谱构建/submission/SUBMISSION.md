# 好任务

文献知识图谱的常见失败：实体是模型凭常识补的概念而非原文真实对象、把共现或综述转述当直接证据、别名重复节点与同名不同物错并、跨篇数值被合成一个结论、节点边无法回到原文。组织方修订明确两篇独立真实论文、JATS 段落 ID、无 PDF 页码。本题值得做，是因为抽得准、连得对、对得齐、查得到回得去，图谱才能被科研用户信任。

# 好作品

交付 `literature-kg-evidence-query` Skill：`scripts/kg.py init` 按 corpus-manifest 建逐来源段落索引（source_id 不符拒绝）；节点/边全部绑定独立 source_id+paragraph_id+逐字短引，禁止 page 定位；关系落地判据=至少一条引文同时提到两端实体；跨篇合并必须每个来源各给含概念名的 merge_basis 引文，同名不同样品/条件记 no_merge_conflicts 不强并；`query` 真实执行 entity/neighbors/concept_across_papers 三类查询（≥3），跨篇概念按来源分组不池化；`check` 重跑查询比对结果、强制每篇文档贡献节点或显式 document_gaps。

# 好效果

本地合成回归（tests/regression.py，python3 直接运行，13 组）全部通过：两篇图谱+4 查询（含诚实 not-found）通过；负例全部被拒——伪造引文、跨来源坏指针、悬空边端点、关系无共同证据、跨篇合并缺 basis、伪造 PDF 页码、手写查询结果、查询不足 3、来源静默缺席；声明 document_gaps 后诚实 partial 通过；空语料诚实通过；索引重复生成字节一致。这些只证明门禁可靠；正式三案例与基础 Agent 对照由平台运行，本提交不含隐藏测试分数或预写答案。GitHub 公开链接将在正式提交时补充。
