# 五段解释规则与判定边界

本规则由 `scripts/interpret.py` 机械执行；本文解释意图与边界。

## 统计与异常重算（stats）

- 逐序列：n、均值、样本标准差、中位数、MAD。
- 方法：MAD>0 → robust_z（z = 0.6745×(v−median)/MAD）；否则标准差>0 → z_score；否则 none。
- 越阈异常：|z| > thresholds.robust_z（默认 3.5）。
- 饱和：值 ≥ instrument.range 上限或 ≤ 下限。
- 趋势：对数值 (x, value) 做最小二乘斜率；方向按斜率符号（eps 1e-9）。
- 数据问题：缺失值（value 非数值）、单位不一致（点单位≠序列单位）、重复不足（组内 <3）。

## 1. 趋势（trends）

- 每个序列恰好一条；direction 与 slope 必须与重算一致（斜率容差 1e-4）。
- basis_points 引 ≥2 个该序列真实点；statement 非空。漏序列即失败。

## 2. 异常点（anomalies）

- 只能标脚本标记的点（越阈或饱和）；正常波动标异常被拒绝。
- deviation = 重算 |z|（容差 0.01）；method/threshold 与重算一致；comparison_basis 非空。
- 每个标记点必须出现；静默忽略被拒绝。
- explained 须引 ≥1 原因；unexplained 须列入 unexplained 文本。

## 3. 可能原因（causes）

- rank 唯一正整数（按证据强度排序）；hypothesis 非空。
- supporting_evidence 每条 quote 在案例字符串中逐字出现；excluding_evidence 为数组（可空）。
- correlation_causation_risk 与 testable_check 非空（可证伪）。

## 4. 复核步骤（recheck_steps）

- ≥1 条；action/purpose 非空。
- target 必须含真实标识（series_id/point_id/batch/replicate_group/channel/sample/log_id）；空泛目标被拒绝。

## 5. 后续实验（followups）

- 有原因或未解释异常时必须有；change/expected_discrimination 非空。
- addresses 指向真实 cause_id 或标记点。

## 数据问题与不确定性

- data_issues 必须逐条覆盖重算的 (series_id, issue, object_id)，不得隐藏，也不得虚构未知问题。
- unexplained 与 uncertainty 为数组，如实填写。
