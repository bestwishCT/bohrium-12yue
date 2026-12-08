# 组织规则与 plan.json 结构

## 目录模板

默认模板：`<项目>/<年份>/<数据类型>/<规范化文件名>`。任务另有约定时以任务为准，并在结果中记录实际模板。数据类型建议词表：`raw`（仪器原始）、`data`（整理后数据）、`analysis`（分析稿）、`docs`（说明与补充材料）、`scans`（扫描件）。项目/年份未知时用语义中性的 `unassigned/`，不得猜测项目号。

## plan.json 结构

```json
{
  "files": [
    {
      "file_id": "F001",
      "action": "ingest",
      "target_path": "PRJ01/2024/data/光谱数据.csv",
      "version_of": null,
      "version_note": "",
      "metadata": {
        "project": {"value": "PRJ01", "source": "filename", "evidence": "PRJ01"},
        "instrument": {"value": null, "source": "missing", "evidence": ""}
      }
    },
    {"file_id": "F002", "action": "duplicate", "canonical_file_id": "F001"},
    {"file_id": "F003", "action": "skip", "skip_reason": "permission denied"}
  ]
}
```

## 判定规则

1. **覆盖**：inventory 中每个 `file_id` 恰好出现一次。漏项、未知 ID、重复条目都会被拒绝。
2. **重复**：`sha256` 完全一致才是重复。`duplicate` 必须指向同哈希、且 action=ingest 的规范文件（保证内容在库中保留一份）。规范副本选择：路径更符合目录模板、文件名信息更完整者；选择理由写入结果。
3. **版本**：`version_candidate_group` 只是词干启发式候选。确认版本关系需要内容差异证据（读文件对比或任务提供的版本说明），`version_note` 必须写明谁替代谁、差异在哪。同哈希不是版本；自指与循环被拒绝。版本链两端都必须入库。
4. **元数据出处**：
   - `filename`：evidence 必须逐字出现在原相对路径中（脚本机械校验）。
   - `content`：evidence 为实际读到的文件内容片段，逐字引用。
   - `sidecar`：evidence 为伴随表格/清单中的原文片段，并注明来源文件。
   - `manual`：人工补录，evidence 写明补录依据与责任人说明。
   - `missing`：value 必须为 null。禁止用"看起来合理"的值填补缺失。
5. **路径安全**：target_path 为库内相对路径；`..`、绝对路径、盘符、反斜杠、空段一律拒绝。两个文件映射到同一目标整体拒绝。已存在且内容不同的目标拒绝覆盖。
6. **不可读文件**：无权限、损坏、超过 `--max-bytes` 的文件只能 skip 并记录真实原因；scan 的 error 字段是证据。
7. **幂等与恢复**：重跑 apply 时同哈希目标记 `already_present`，库内容不变；失败副本被删除并记 `failed`，修复原因后重跑即可续作。日志记录 plan 文件哈希，保证"同一计划可复跑"。
