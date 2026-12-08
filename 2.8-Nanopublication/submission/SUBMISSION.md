# 好任务

把论文结论变成可机器读取的知识单元时，常见失败是：整段摘要塞进一个"断言"字段、证据片段并不真正支撑断言、主体与关系方向凭常识补全、来源元数据缺失被悄悄填上看似合理的 DOI/年份。这样的"Nanopublication"无法回溯、无法去重、无法被下游程序信任。本题值得做，是因为拆得细、对得上、追得回、读得懂是知识单元进入可信知识库的门槛。

# 好作品

交付 `nanopub-assertion-builder` Skill：受控关系词表（10 类）+ 单一三元组 + 条件限定；`scripts/nanopub.py export` 先硬校验再导出——引文逐字属于所标段落、subject/object 必须真实出现在证据引文中、statement 单句且不得整段照搬、indirect 必须写推断依据、重复三元组拒绝、置信度必须给依据；导出 JSON 四层结构（assertion/evidence/provenance/pubinfo）与确定性 TriG 三命名图；`check` 拒绝手改导出、强制来源缺口显式声明（有缺口不得 complete）、段落全量覆盖（支撑断言或 unused+原因）。

# 好效果

本地合成回归（tests/regression.py，python3 直接运行，13 组）全部通过：三条原子断言（含 indirect）导出 JSON+TriG 且重复运行字节一致；负例全部被拒——伪造引文、主体缺证据、词表外关系、indirect 无依据、整段照搬、复合句、重复三元组、来源年份缺失未声明、有缺口标 complete、段落漏覆盖、手改导出 provenance、契约缺字段；空输入诚实通过。这些只证明门禁可靠；正式三案例与基础 Agent 对照由平台运行，本提交不含隐藏测试分数或预写答案。GitHub 公开链接将在正式提交时补充。
