---
name: figure-data-readout
description: Read scientific figures into unit-bearing structured data via tick-based pixel calibration (linear/log, y-down aware), error-bar conversion, extrapolation flags, verbatim table readings, direct_read/inferred/undetermined claim classes and explicit gap preservation for caption-only figures. Use for 科研图表解析、曲线数据提取、坐标轴与单位识别、光谱峰位读取、统计图表误差线、多子图关联、图表数值核验, and tasks providing /input/case.json plus /input/task.md with figure images and tables, requiring /app/output/result.json.
---

# 科研图表解析：标定读数 + 证据分级 + 缺口诚实

## 目标与边界

把每例给出的原图片读成带单位、可复核的结构化数据，把全部原表逐字读成表格记录；对只有图注、没有像素的图明确列缺口，不构造数据。聚焦"读得准、提得全、讲得清、交得出"，不做仅凭图像判定物质组成之类的过度推断。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md`、`environment/resources.yaml`，确认实际提供的图片与表格清单；以实际材料为准，不按领域标签补造。
2. 每个数值必须能回到像素位置（point_id + x_pixel/y_pixel）或表格单元格（table_id + row/col + 逐字 cell）。
3. 结论分三级：`direct_read`（图中直接可读，必须带定位证据）、`inferred`（合理推断，必须写 basis）、`undetermined`（无法确定，不得断言数值）。
4. 无像素的图注图进入 `gap_figures` 并保留到结果；不得为其生成任何数据点。
5. `/app/output/result.json` 含正确 `case_id` 与案例 `output_contract` 全部字段；中间文件在 `/app/work`；尽早保存诚实部分结果。

## 执行流程

### 1. 建立标定（calibration.json）

对每张有像素的图，人工（可借助渲染放大）读取坐标轴：类型 linear/log、轴名、单位、至少 2 个刻度参考点 `{pixel, value}`（图像坐标，y 向下；y 轴刻度值随像素递减是正常的，脚本支持双向单调）。图例系列名逐字记录。格式见 [calibration-and-claims.md](references/calibration-and-claims.md)。把案例 `output_contract` 复制到 calibration.json 顶层。

```bash
python3 /skills/weekly-skill/scripts/figread.py calibrate --calibration /app/work/calibration.json --out /app/work/lock.json
```

拒绝：刻度共点、非单调、log 轴非正值、线性刻度不共线、缺单位、图例缺失。

### 2. 读点并转换（points.json → data.json/csv）

逐系列读取数据点/峰位/柱顶/误差线端点的像素坐标，写 `points.json`（point_id、figure_id、series、x_pixel、y_pixel、read_basis、可选 y_error_pixels）。

```bash
python3 /skills/weekly-skill/scripts/figread.py convert --calibration /app/work/lock.json --points /app/work/points.json --out /app/work/data.json
```

脚本按标定公式换算（linear 插值 / log 指数插值），误差线两端分别换算并按数值排序，超出刻度标定范围的点标 `extrapolated: true`。同时输出 CSV。图例外系列、缺口图上的点、坏指针都会被拒绝。

### 3. 原表逐字转录（tables.json）

每张原表：table_id、source_locator、columns、rows（单元格逐字字符串，含单位写法）。数值读数在结果中写 `table_readings`（table_id、row、col、value、unit），check 会对照单元格原文核验，越界行列拒绝。

### 4. 组装结果并过门禁

结果含：claims（三级证据分类）、table_readings、figure_gaps、series_gaps（图例中读不出的系列及原因）、uncertainty、状态。

```bash
python3 /skills/weekly-skill/scripts/figread.py check --calibration /app/work/lock.json --data /app/work/data.json --tables /app/work/tables.json --result /app/output/result.json
```

拒绝：direct_read 无证据/伪造点指针、inferred 无 basis、undetermined 断言数值、表格读数与单元格不符、图例系列既无数据也无缺口声明、缺口图被丢弃、契约字段缺失。

### 5. 多子图与图注关联

子图编号（a/b/c）逐一对应，不跨子图错配；图注引文作为证据时须逐字并给 source_locator。正文对图的转述与图中直接可读内容分开标注。

## 异常处理

| 情况 | 处理 |
|---|---|
| 无刻度/刻度被裁剪 | 不得标定；列 figure_gaps 或 series_gaps，状态 partial |
| 单位不明 | 读 axis label 与图注；仍不明则 unit 标 "unknown" 并进 uncertainty，不得猜 |
| 曲线重叠/过曝 | 只读可分辨部分，其余列 series_gaps |
| 对数轴误判 | 用 ≥3 刻度做共线/对数共线校验，失败即拒绝标定 |
| 图片缺失只有图注 | gap_figures 登记，禁止构造数据 |
| 空点集 | 合法空数据 + 全量 series_gaps，诚实 partial |

## 资源

- `scripts/figread.py`：calibrate / convert / check，Python 3.9+ 标准库，确定性。
- `references/calibration-and-claims.md`：输入格式、换算公式、证据分级判据。
- `references/minimal-example.md`：合成最小示例（非正式答案）。
