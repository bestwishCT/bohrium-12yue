# 好任务

论文公式阅读的失败模式很具体：上下标与分式结构转写失真、变量表把常识猜测冒充原文定义、代入复算不带量纲导致单位错误与数量级错误漏检；更隐蔽的是在根本没有公式表示的案例里"反推"公式、把未知填 0。本题值得做，是因为公式是方法复现与结果核验的枢纽，认得准、讲得清、算得回缺一不可。

# 好作品

交付 `equation-parse-and-verify` Skill：`scripts/eqcheck.py parse` 对出版商 MathML（publisher-source.xml / source-formulas.xml 派生子集）做确定性 LaTeX 转换，覆盖分式、上下标、根式、围栏、上下限、矩阵与希腊字母，保留 formula_id/source_id，不支持节点诚实记 unparsed；变量表强制三分法（stated 必须逐字引文+定位、inferred/common_knowledge 必须写依据），符号全覆盖或显式 gap；`evaluate` 用安全 AST 求值+全程 SI 量纲跟踪复算数值声明，词头/复合单位/仿射温度换算，verdict 区分 within_tolerance/deviation/unit_mismatch/error 并落盘全部中间值；`check` 把缺失公式表示的案例锁在 partial/insufficient_evidence 分支，禁止伪造复算。

# 好效果

本地合成回归（tests/regression.py，python3 直接运行，14 组）全部通过：MathML 分式/上标/希腊字母转换逐字符精确且重复运行字节一致；动能复算与 mJ 词头换算精确；负例全部被拒或正确分类——量纲不符、数量级偏差、除零、负容差、伪造符号、stated 缺逐字引文、符号漏项、inferred 无依据、引用不存在公式、缺失分支标 complete 或伪造复算、坏 XML、不支持 MathML 却标 complete。这些只证明工具可靠；正式三案例与基础 Agent 对照由平台运行，本提交不含隐藏测试分数或预写答案。GitHub 公开链接将在正式提交时补充。
