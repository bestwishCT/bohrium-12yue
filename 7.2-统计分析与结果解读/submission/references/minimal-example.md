# 最小调用示例（合成示意，非正式案例结果）

数据为合成演示，数字来自对本示例实际运行脚本的输出，不代表任何正式测试案例或测评得分。

## 示例输入 `data.csv`

```csv
id,group,y
a1,A,10.2
a2,A,9.8
a3,A,10.5
a4,A,10.1
a5,A,9.9
a6,A,10.3
b1,B,12.1
b2,B,11.8
b3,B,12.5
b4,B,12.0
b5,B,11.9
b6,B,12.3
m1,A,NA
```

## 调用

```bash
printf '{"value":"y","group":"group","method":"welch"}' > params.json
python3 scripts/stats.py test --data data.csv --params params.json --out test.json
printf '{"entries":[{"kind":"test","params":{"value":"y","group":"group","method":"welch"},"result":<test.json内容>}' > results.json
python3 scripts/stats.py check --data data.csv --results results.json
```

小样本（n=6/组）下 `auto` 会选 Mann–Whitney；此处按任务显式指定 welch 以演示接口，caveats 会提示正态性不可靠。

## 示意输出（实际运行结果节选）

```json
{
  "method": "welch",
  "statistic": -13.127327704954562,
  "df": 9.999019800039207,
  "p_value": 1.2515669515416293e-07,
  "mean_diff": -1.9666666666666668,
  "mean_diff_ci95": [-2.3004790567557287, -1.6328542765776048],
  "effect_size": {"name": "hedges_g", "value": -6.996061093103953,
                  "ci95": [-10.264313158847973, -3.7278090273599327]},
  "groups": {"A": {"n": 6, "mean": 10.133333333333333, "excluded_missing": 1},
             "B": {"n": 6, "mean": 12.1, "excluded_missing": 0}}
}
```

要点：`NA` 行被排除并计数（`excluded_missing: 1`），没有按 0 计入；方向为 A−B（负值=A 更低）；`check` 输出 `{"status": "checked", "entries_verified": 1}` 后方可交付。若把 `groups.A.n` 改成 7（把缺失算进样本）或改写 p 值，`check` 会拒绝。