# 最小调用示例（合成示意，非正式案例答案）

以下均为手工构造的合成示意，仅说明接口与流程。

## sources.json（节选）

```json
{"sections": [{"id": "s1", "heading": "结果",
   "text": "改性样品循环 300 次后容量保持率为 90.5%，对照组为 80.2%。"}],
 "figures": [], "tables": []}
```

## 生成

```bash
python3 scripts/deckedit.py generate --plan plan.json --sources sources.json --out v1.pptx
# stdout: {"status": "generated", "slide_count": 6, "version": 1, ...}
```

## 一轮编辑 ops.json（示意）

```json
{"ops": [
  {"op": "replace_text", "slide": 4, "old": "对照组仅 80.2%",
   "new": "对照组保持率 80.2%", "reason": "评审要求明确对照指标含义"},
  {"op": "set_notes", "slide": 4,
   "text": "先给结论再展开曲线；被问误差时回指结果段第1句。", "reason": "备注补充答辩提示"}
]}
```

```bash
python3 scripts/deckedit.py edit --deck v1.pptx --ops ops.json --sources sources.json --out v2.pptx --log changes-v2.json
python3 scripts/deckedit.py diff --a v1.pptx --b v2.pptx --out diff.json
python3 scripts/deckedit.py check --deck v2.pptx --plan plan.json --sources sources.json --result result.json --baseline v1.pptx
```

## 示意输出

- `edit` stdout：`{"status": "edited", "ops_applied": 2, ...}`；日志含 before/after 与 sha256。
- 把 80.2% 改成 80%：拒绝 `numbers 80 not found in sources`（取整即失真）。
- `old` 写错一个字：拒绝 `matches 0 paragraphs`，整批不写盘。
- 回退：直接用 v1.pptx；重放同一 ops 得到的 v2 字节级一致。

完整可运行样例见 sibling `tests/regression.py`（临时目录生成 pptx 并解包断言，不在提交包内放置二进制）。
