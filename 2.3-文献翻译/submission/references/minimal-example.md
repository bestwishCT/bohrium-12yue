# 最小调用示例（合成示意，非正式案例答案）

合成英译中单段示例：

原文 P001："Graphene oxide membranes show a permeance of 12.5 L m-2 h-1 under 2 bar, consistent with prior reports [12]."

术语表：`[{"source_term": "graphene oxide", "target_term": "氧化石墨烯", "rejected_variants": ["石墨烯氧化物"]}]`

```bash
python3 scripts/transcheck.py segment --source source.json --out work/
python3 scripts/transcheck.py check --source source.json --glossary glossary.json --translation translation.json --result result.json
```

示意译文："氧化石墨烯膜在 2 bar 下的渗透通量为 12.5 L m-2 h-1，与先前报道 [12] 一致。"

示意输出：`{"status": "checked", "paragraph_count": 1, "translated_count": 1, ...}`。

负例示意：把译名写成"石墨烯氧化物"、删掉"[12]"、或把 12.5 改成"十二点五"而不声明豁免，check 都会非零退出并指出具体段落与原因。
