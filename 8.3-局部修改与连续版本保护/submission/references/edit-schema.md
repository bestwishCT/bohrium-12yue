# edit.json 与版本规则（合成约定，正式案例以输入为准）

## edit.json

```json
{
  "new_version_id": "v2",
  "target": {"element_id": "obj1", "changes": {"fill": "#d62728"}},
  "protected": ["bg", "obj2", "label1"],
  "summary": "recolor reactor"
}
```

- protected 可为 id 列表或 "all_other"（默认）；target 不得在保护列表内。
- changes 允许键：fill、stroke（#RRGGBB）、stroke-width（>0）、opacity（0..1）、text（仅 <text> 目标）、shape（rect/circle/ellipse，保持中心与尺寸）。
- 其他键（如 x/y/d/path）一律拒绝：局部修改不等于移动或重绘几何。

## 版本登记 versions.json

{"versions":[{"version_id","file","sha256","parent","summary"}]}；init 登记底图（parent=null），apply 追加新版本（parent=base-id）。

## 保护校验（写出后重解析）

- 根属性字典相等。
- 除 target 子树外，所有元素按文档序的规范化序列化逐字相等。
- 任一差异 → 丢弃输出并报错。

## 连续轮次

第 n 轮必须 --base 第 n-1 轮输出文件、--base-id 其登记 id；文件哈希与登记不符即拒绝。已确认修改因逐轮继承而保留。

## 合成示例（非正式答案）

v1 中 obj1 fill=#1f77b4 → v2 改 #d62728（其余元素逐字不变）→ v3 shape=circle（中心 25,20 保持，fill 仍 #d62728）。用 v2 文件冒充 v1 底图 → "wrong base image" 拒绝；登记后追加注释篡改 v2 → verify 报 hash mismatch。
