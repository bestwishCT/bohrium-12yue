# DW02 运行时路径与输出自查

## 路径

- 输入：`/input/case.json` 与 `/input/materials/`；或按案例包 `environment/cases/C0X/input.json`、`environment/common/task-instruction.txt`、`environment/common/output-requirements.md`、`environment/resources.yaml`。
- 工作区：`/app/work/`（input.json 台账、findings.json、修订稿中间版）。
- 交付：`/app/output/result.json`（最终响应或落盘均可，字段一致）。

## result.json 要点

- `case_id` 与输入一致；遵循 common 输出契约与原案例字段。
- `result.text`：完整修订稿（不是片段、不是改动列表），段落结构与原稿对应，可继续编辑。
- `evidence.changes`：主要改动逐条留痕，引文逐字可回查。
- `status`：complete/partial/failed；partial 必须列 uncertainties。
- `uncertainties`：材料缺口、拿不准而保留的表达、待人工确认项。

## 交付前自查

1. 授权外段落与锁定片段逐字未动、顺序不变。
2. 必要限定、阴性结果、真实限制、比较对象、作者建议全部保留。
3. 修订稿数字 ⊆ 原稿 ∪ 记录；没有新增无据退让。
4. 已确认多余表达被清理且有改动记录；准确部分保持原样。
5. 每条改动引文真实逐字；删除无据表达的依据口径诚实（null + 理由）。
6. check 通过；部分完成不标 complete。
