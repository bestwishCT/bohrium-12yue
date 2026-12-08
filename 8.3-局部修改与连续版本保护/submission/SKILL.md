---
name: local-edit-version-guard
description: Apply localized color/material/shape/asset edits to exactly the declared target while protecting every other region byte-for-byte, chain continuous edit rounds on the specified base version with SHA-256 verification, inherit prior confirmed edits, and keep an auditable version registry and before/after edit log; guides masked image-generation edits for bitmaps under the same rules. Use for 局部修改、版本保护、连续修改、底图版本、保护区域、G03、local edit、version chain.
---

# 局部修改与连续版本保护（G03）

## 目标

只改图中指定部分（颜色/材质/形状/素材替换），其余区域保持原样；连续多轮修改每轮基于指定底图版本，完整继承此前已确认的修改，不丢稿、不选错底图。

## 不可违反的约定

1. 先读 `/input/case.json`、`/input/task.md`：每轮的底图版本、目标对象、修改内容、保护范围以输入为准。
2. 底图必须哈希校验：文件 SHA-256 与版本登记一致才允许修改；不一致即拒绝（防止选错底图丢改）。
3. 只有声明的 target 元素可变；其他所有元素（含无 id 元素与根属性）写出后重新解析逐字比对，任何差异即丢弃输出。
4. protected 列表不得包含 target；未声明保护时默认 all_other。
5. 修改键限 fill/stroke/stroke-width/opacity/text/shape；不得凭空新增元素或恢复原图不存在的实验细节。
6. 每轮产出新版本 + 父子链 + before/after 修改记录；result.json 满足案例 output_contract。

## 运行路径

### A. 矢量路径（标准库，确定性）

```bash
python3 /skills/weekly-skill/scripts/local_edit.py init --svg base.svg --version-id v1 --registry /app/work/versions.json
python3 /skills/weekly-skill/scripts/local_edit.py apply --base v1.svg --base-id v1 --registry /app/work/versions.json --edit round2.json --out /app/work/r2
python3 /skills/weekly-skill/scripts/local_edit.py verify --registry /app/work/versions.json --dir /app/work/chain
```

- edit.json 字段见 `references/edit-schema.md`。shape 转换在 rect/circle/ellipse 间保持中心与尺寸。
- 连续轮次：第 n 轮 --base 指向第 n-1 轮输出、--base-id 指向其登记版本；已确认修改自然继承。
- verify 校验每版文件哈希、父链存在、无环。

### B. 位图路径（生图模型）

照片级局部修改：把 target/保护范围写成掩膜与 prompt 约束（"仅替换 X 的颜色为 #…；背景、其他对象、文字逐像素不变；基于版本 vN"），调用生图模型；生成后与底图做保护区域像素比对（环境有 PIL/numpy 时数值比对，否则目视+哈希记录），不一致带差异重试；版本登记与修改记录仍用脚本管理。不得用生图模型"恢复"原图不存在的细节。

## 执行流程

1. 读输入 → init 登记底图版本。
2. 逐轮：构造 edit.json → apply（哈希校验+保护校验）→ 检查 edit-log。
3. 全部轮次后 verify 版本链；对照输入确认每轮底图版本正确。
4. 产出修改前后对照（before/after 属性或截图说明）与修改记录，按 output_contract 写 result.json。

## 异常处理

| 情况 | 处理 |
|---|---|
| 底图哈希不符/版本未登记 | 拒绝，提示选错底图 |
| target 在保护列表/不存在 | 拒绝 |
| 空修改/非法修改键 | 拒绝 |
| 非目标内容变化 | 内部校验失败，丢弃输出 |
| 登记后文件被篡改 | verify 报 hash mismatch |

## 适用范围与资源

成组文字与语言版本排版归 G04；本 Skill 不捏造实验细节。Python 3.9+ 标准库、确定性、无网络。

- `scripts/local_edit.py`：init/apply/verify。
- `references/edit-schema.md`：字段、允许键与合成示例。
- 本地合成回归见 sibling `tests/regression.py`（10 组）。
