# 字段映射、去重与合并规则

本文件定义 `scripts/federation.py` 实际执行的规则。规则与脚本不一致时以脚本为准并修复文档。

## 1. 跨库字段映射

| 规范字段 | 接受的原始键（按序取第一个非空） | 归一化 |
|---|---|---|
| title | title, title_en, paper_title, name, 标题, 题名 | 空白折叠；标题键 = NFKC + casefold + 仅保留字母数字 |
| authors | authors, author, creators, 作者 | 字符串按 `;`/`and`/`&`/`、`/`，` 拆分；对象取 name 或 given+family；作者键 = 各姓名归一化后排序 |
| year | year, publication_year, published_year, pub_year, 年份 | 提取第一个 18xx–20xx 四位年份；无则空 |
| venue | venue, journal, container_title, container-title, publication, source_title, 期刊 | 空白折叠；冲突比较用 casefold |
| doi | doi, DOI, article_doi | 去 `https://doi.org/`、`doi:` 前缀与尾部标点，casefold |
| type | type, publication_type, genre, document_type, 文献类型 | 空白折叠；冲突比较用 casefold |
| url | url, link, landing_page | 空白折叠；按优先级合并，不设冲突门禁 |

缺失（所有来源都没有值）与未知（库失败导致无法知道）必须分开表述：前者是字段级 `missing`，后者进入 `failed_databases` 缺口。

## 2. 去重判据（basis）

- `single_record`：簇内恰好 1 条记录。
- `doi_exact`：≥2 条，且所有成员的归一化 DOI 非空且完全一致。脚本机械复核。
- `title_author_year`：≥2 条，归一化标题一致且 ≥12 字符、年份一致且非空、至少一个共同作者键。脚本机械复核。
- `manual`：≥2 条，必须写 `notes` 说明判定理由，并附至少一条逐字证据（`record_id` + `quote`，quote 必须在该成员原始 JSON 的字符串值中逐字出现）。用于标题改写、翻译标题、作者顺序差异等自动判据覆盖不了的情形。

启发式 `suggested_duplicate_groups`（DOI 键或标题键相同）只是提示，不是结论；Agent 必须逐簇确认或改判。不同作品不得因标题相似被强行归并。

## 3. 冲突消解

身份字段 = title, authors, year, venue, doi, type。簇内同一字段出现 >1 个不同归一化签名即冲突：

- 每个冲突必须有一条 `conflict_resolutions`：`cluster_id` + `field` + `chosen_value` + `rule` + `rationale`。
- `chosen_value` 必须逐字等于某成员的真实取值（authors 为归一化姓名列表）。
- `rule=source_priority`：必须取 `field_priority` 中优先级最高且该字段非空的库的值；脚本复核。
- `rule=manual`：必须写理由（例如"期刊全称优于缩写"）。
- 没有冲突的字段不得声明裁定；未裁定冲突阻止合并。

## 4. 合并与 provenance

每个规范字段取优先级最高的非空成员值（冲突字段取裁定值），并记录 `provenance = {record_id, db, source_path, raw_key}`。`source_path` 指向原始 case.json 中该记录的位置，`raw_key` 是实际使用的原始键名。任何合并值都可以沿"库—查询—原始响应—映射—去重—合并"链路回放。

## 5. 覆盖口径

- `per_db`：每库状态、实际查询、记录数、出现过的字段。
- `field_coverage`：每字段在簇级的填充/缺失数与提供库集合。
- `single_source_clusters`：多库任务中仅被一个库收录的簇（潜在覆盖盲区，不是错误）。
- `failed_databases` + `gaps`：状态不在 {ok, success, completed} 的库，连同其未完成的查询原样列出。
- 覆盖率只对"已取回的快照"计算；不得声称对未查询的库或全网覆盖。

## 6. 确定性

簇按（归一化标题，簇 ID）排序；成员按（库优先级，输入序号）排序；所有 JSON 输出固定键序与缩进。相同输入重复运行字节一致。
