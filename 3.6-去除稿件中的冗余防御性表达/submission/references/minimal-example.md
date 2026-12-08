# 最小调用示例（合成示意，非正式案例答案）

以下为自编合成稿件，仅说明接口。

## input.json（片段）

```json
{
  "case_id": "demo",
  "records": "研究记录：干预组成绩提高12分，对照组无显著变化（阴性结果）。记录未报告其他干扰因素。",
  "original": "干预组成绩提高12分，对照组无显著变化（阴性结果）。\n\n不能排除其他未知因素的影响，读者应对结果继续存疑。",
  "authorized_paragraphs": [0, 1],
  "protected": [{"id": "P1", "kind": "negative_result", "text": "对照组无显著变化（阴性结果）"}],
  "supported_limitations": [],
  "redundant_targets": [{"id": "D1", "text": "不能排除其他未知因素的影响，读者应对结果继续存疑。"}]
}
```

## 调用

```bash
python3 scripts/dehedge_guard.py scan --input input.json --out findings.json
# 修订：删除第2段无据疑虑，保留第1段；登记 changes（record_basis=null，理由=记录未报告）
python3 scripts/dehedge_guard.py check --input input.json --result result.json
```

## 示意输出

```json
{"change_count": 1, "errors": [], "kept_unchanged": false, "status": "checked", "warnings": []}
```

若修订稿删掉了"阴性结果"或改动了授权外段落，check 会拒绝。
