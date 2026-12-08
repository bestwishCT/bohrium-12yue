# 最小调用示例（合成示意，非正式案例答案）

以下输入、输出均为本地合成示意，仅说明接口与流程；不是任何正式案例的结果。

## 合成输入

材料目录 `demo-src/`：

```
demo-src/PRJ01-2024_光谱数据.csv      内容: wavelength,intensity\n400,12.5
demo-src/copy of data.csv            内容与上一文件完全相同（重复下载）
demo-src/分析稿_v1.md                 第一版结论
demo-src/分析稿_v2.md                 第二版结论（峰位修正）
```

`case.json`（示意）：`{"case_id": "demo-001", "output_contract": {"required": ["case_id", "status", "files", "uncertainty"]}}`

## 调用

```bash
python3 scripts/library.py scan --root demo-src --out work --case case.json
# 人工核对 inventory 后将 scan_verified 置 true
python3 scripts/library.py apply --inventory work/inventory.json --plan plan.json --dest library --out work/log.json
python3 scripts/library.py manifest --root library --out work/manifest.json
python3 scripts/library.py verify --manifest work/manifest.json --root library
python3 scripts/library.py check --inventory work/inventory.json --log work/log.json --result result.json
```

plan.json 要点：csv 文件 ingest 到 `PRJ01/2024/data/光谱数据.csv`（metadata.project 出处 filename，evidence "PRJ01"）；`copy of data.csv` 记 duplicate 指向 csv；v2 文件 `version_of` 指向 v1 并写明差异。

## 示意输出（节选）

`apply`  stdout：

```json
{"status": "ok", "summary": {"input_count": 4, "logged_count": 4, "copied": 3, "already_present": 0, "duplicate_recorded": 1, "skipped": 0, "failed": 0}}
```

`result.json`（示意，字段以实际案例契约为准）：

```json
{
  "case_id": "demo-001",
  "status": "complete",
  "files": [
    {"file_id": "F001", "relpath": "PRJ01-2024_光谱数据.csv", "action": "ingest", "target": "PRJ01/2024/data/光谱数据.csv", "sha256": "<实际哈希>"},
    {"file_id": "F002", "relpath": "copy of data.csv", "action": "duplicate", "canonical_file_id": "F001"},
    {"file_id": "F003", "relpath": "分析稿_v1.md", "action": "ingest", "target": "PRJ01/2024/analysis/分析稿_v1.md"},
    {"file_id": "F004", "relpath": "分析稿_v2.md", "action": "ingest", "version_of": "F003", "version_note": "峰位由 400 nm 修正为 405 nm"}
  ],
  "uncertainty": []
}
```

`check` 输出 `{"status": "checked", "errors": [], "warnings": []}` 后方可交付。
