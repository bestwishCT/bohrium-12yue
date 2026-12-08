# graph.json 字段与规则（合成约定，正式案例以输入为准）

```json
{
  "case_id": "...",
  "nodes": [{"id": "A", "label": "Ligand"}],
  "edges": [{"source": "A", "target": "B", "kind": "directed", "label": "binds"}],
  "layout": {"orientation": "vertical"}
}
```

- kind ∈ directed / bidirectional / undirected；label 可选（边含义）。
- orientation ∈ vertical（逐层向下）/ horizontal（逐层向右）。
- 节点 id 唯一非空；边端点必须存在；自环拒绝（分层模板不支持）。

## 布局算法（确定性）

1. 分层：对 directed/bidirectional 边做最长路径分层（Kahn 拓扑）；有环时剩余节点按输入顺序接在已分层之后并警告。
2. 节点框：宽 = max(20mm, 标签估宽+8mm)，高 11mm；标签估宽 CJK 1.0em、ASCII 0.55em。
3. 同层节点沿交叉轴等距分布；层间距 22mm。
4. 边：中心连线裁剪到两框边界；directed 加终点 marker，bidirectional 两端，undirected 无。

## check 校验项

- 节点 id 集合、标签文本逐字、边 (source,target,kind) 集合与数量。
- marker 与 kind 精确对应；directed/bidirectional 的 (x2,y2) 必须比 (x1,y1) 更靠近 target 中心（几何反箭头检测）。
- 节点框两两不重叠。
- 相邻层平均坐标沿 orientation 方向递增。

## 合成示例（非正式答案）

A→B→C→D 链 + B↔D + A—C：竖版渲染后 B.cy > A.cy；把 A→B 的 x1/y1 与 x2/y2 对调 → check 报 "arrow tip points at source (reversed)"；删除节点 C → "node set mismatch"。
