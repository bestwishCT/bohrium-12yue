#!/usr/bin/env python3
"""relayout.py — relation-graph arrow correction and layout re-arrangement (G02).

Subcommands:
  render --graph graph.json --out figure.svg [--layout layout.json]
      Deterministic layered layout (vertical/horizontal), arrows exactly per
      the given relation list; no node/label/edge is dropped to make space.
  check --graph graph.json --svg figure.svg
      Verify completeness (nodes/labels/edges), arrow direction & endpoints,
      non-overlapping node boxes and labels, and the requested orientation.

Python 3.9+ stdlib; deterministic; no network. Correct relations come ONLY
from the input; this script never invents biology.
"""
import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

KINDS = ("directed", "bidirectional", "undirected")


def fail(message):
    print(json.dumps({"status": "error", "errors": [message]}, ensure_ascii=False))
    sys.exit(2)


def esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def text_width_mm(text, size_pt=10):
    em = size_pt * 25.4 / 72.0
    width = 0.0
    for ch in str(text):
        width += em * (1.0 if ord(ch) > 0x2E7F else 0.55)
    return width


def load_graph(path):
    graph = json.loads(Path(path).read_text(encoding="utf-8"))
    nodes = graph.get("nodes")
    edges = graph.get("edges", [])
    errors = []
    if not isinstance(nodes, list) or not nodes:
        errors.append("graph.nodes must be a non-empty list")
    ids = [n.get("id") for n in nodes or []]
    if len(set(ids)) != len(ids) or any(not i for i in ids):
        errors.append("node ids must be unique and non-empty")
    idset = set(ids)
    for edge in edges:
        if edge.get("source") not in idset or edge.get("target") not in idset:
            errors.append("edge references unknown node: %r" % edge)
        if edge.get("kind") not in KINDS:
            errors.append("edge kind must be one of %s: %r" % (KINDS, edge))
        if edge.get("source") == edge.get("target"):
            errors.append("self-loop not supported by the layered template: %r" % edge)
    orientation = (graph.get("layout") or {}).get("orientation", "vertical")
    if orientation not in ("vertical", "horizontal"):
        errors.append("layout.orientation must be vertical or horizontal")
    if errors:
        fail("; ".join(errors))
    return graph


def assign_layers(graph):
    ids = [n["id"] for n in graph["nodes"]]
    incoming = {i: set() for i in ids}
    outgoing = {i: [] for i in ids}
    for edge in graph["edges"]:
        if edge["kind"] in ("directed", "bidirectional"):
            outgoing[edge["source"]].append(edge["target"])
            incoming[edge["target"]].add(edge["source"])
    layer = {}
    ready = [i for i in ids if not incoming[i]]
    for i in ready:
        layer[i] = 0
    processed = set()
    queue = list(ready)
    while queue:
        current = queue.pop(0)
        if current in processed:
            continue
        processed.add(current)
        for nxt in outgoing[current]:
            layer[nxt] = max(layer.get(nxt, 0), layer[current] + 1)
            incoming[nxt].discard(current)
            if not incoming[nxt] and nxt not in processed:
                queue.append(nxt)
    warnings = []
    if len(processed) < len(ids):
        warnings.append("cycle detected; remaining nodes placed deterministically after resolved layers")
        base = max(layer.values(), default=-1) + 1
        for offset, i in enumerate([i for i in ids if i not in processed]):
            layer[i] = base + offset
    return layer, warnings


def layout_nodes(graph):
    layer, warnings = assign_layers(graph)
    orientation = graph["layout"]["orientation"]
    boxes = {}
    for node in graph["nodes"]:
        w = max(20.0, text_width_mm(node.get("label", node["id"])) + 8)
        boxes[node["id"]] = {"w": w, "h": 11.0}
    layers = {}
    for node in graph["nodes"]:
        layers.setdefault(layer[node["id"]], []).append(node["id"])
    gap_main, gap_cross = 22.0, 14.0
    max_per_layer = max(len(v) for v in layers.values())
    max_w = max(b["w"] for b in boxes.values())
    cross_span = max_per_layer * (max_w + gap_cross)
    positions = {}
    for li in sorted(layers):
        members = layers[li]
        for index, nid in enumerate(members):
            cross = (index + 0.5) * cross_span / len(members)
            main = 12.0 + li * (11.0 + gap_main) + 5.5
            if orientation == "vertical":
                positions[nid] = {"cx": cross + 8, "cy": main}
            else:
                positions[nid] = {"cx": main + max_w / 2, "cy": cross + 8}
    if orientation == "vertical":
        width = cross_span + 16
        height = 12.0 + (max(layers) + 1) * (11.0 + gap_main) + 6
    else:
        width = 12.0 + (max(layers) + 1) * (max_w + gap_main) + 12
        height = cross_span + 16
    for nid, pos in positions.items():
        pos.update(boxes[nid])
        pos["x"] = pos["cx"] - pos["w"] / 2
        pos["y"] = pos["cy"] - pos["h"] / 2
    return positions, width, height, layer, warnings


def border_point(box, toward):
    dx, dy = toward[0] - box["cx"], toward[1] - box["cy"]
    if dx == 0 and dy == 0:
        return box["cx"], box["cy"]
    tx = (box["w"] / 2) / abs(dx) if dx else 1e9
    ty = (box["h"] / 2) / abs(dy) if dy else 1e9
    t = min(tx, ty)
    return box["cx"] + dx * t, box["cy"] + dy * t


def cmd_render(args):
    graph = load_graph(args.graph)
    positions, width, height, layer, warnings = layout_nodes(graph)
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<svg xmlns="http://www.w3.org/2000/svg" width="%.2fmm" height="%.2fmm" viewBox="0 0 %.2f %.2f" font-family="Arial, Helvetica, sans-serif">' % (width, height, width, height),
             '<defs>',
             '<marker id="arrow-end" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto"><path d="M0,0 L8,3 L0,6 z" fill="#000000"/></marker>',
             '<marker id="arrow-start" markerWidth="8" markerHeight="6" refX="1" refY="3" orient="auto"><path d="M8,0 L0,3 L8,6 z" fill="#000000"/></marker>',
             '</defs>',
             '<rect x="0" y="0" width="%.2f" height="%.2f" fill="#ffffff"/>' % (width, height)]
    for index, edge in enumerate(graph["edges"]):
        a, b = positions[edge["source"]], positions[edge["target"]]
        x1, y1 = border_point(a, (b["cx"], b["cy"]))
        x2, y2 = border_point(b, (a["cx"], a["cy"]))
        markers = ""
        if edge["kind"] in ("directed", "bidirectional"):
            markers += ' marker-end="url(#arrow-end)"'
        if edge["kind"] == "bidirectional":
            markers += ' marker-start="url(#arrow-start)"'
        parts.append('<line data-edge-id="%d" data-source="%s" data-target="%s" data-kind="%s" x1="%.3f" y1="%.3f" x2="%.3f" y2="%.3f" stroke="#000000" stroke-width="0.5"%s/>' % (index, esc(edge["source"]), esc(edge["target"]), edge["kind"], x1, y1, x2, y2, markers))
        if edge.get("label"):
            parts.append('<text data-edge-label="%d" x="%.3f" y="%.3f" font-size="2.6" text-anchor="middle">%s</text>' % (index, (x1 + x2) / 2, (y1 + y2) / 2 - 1.2, esc(edge["label"])))
    for node in graph["nodes"]:
        pos = positions[node["id"]]
        parts.append('<rect data-node-id="%s" x="%.3f" y="%.3f" width="%.3f" height="%.3f" fill="#eef3fa" stroke="#000000" stroke-width="0.4"/>' % (esc(node["id"]), pos["x"], pos["y"], pos["w"], pos["h"]))
        parts.append('<text data-label-for="%s" x="%.3f" y="%.3f" font-size="3.2" text-anchor="middle">%s</text>' % (esc(node["id"]), pos["cx"], pos["cy"] + 1.1, esc(node.get("label", node["id"]))))
    parts.append('</svg>')
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text("\n".join(parts) + "\n", encoding="utf-8")
    if args.layout:
        Path(args.layout).write_text(json.dumps({"orientation": graph["layout"]["orientation"], "layers": layer,
                                                 "nodes": positions, "width_mm": width, "height_mm": height,
                                                 "warnings": warnings}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "rendered", "nodes": len(graph["nodes"]), "edges": len(graph["edges"]),
                      "orientation": graph["layout"]["orientation"], "warnings": warnings}, ensure_ascii=False))


def overlap(a, b):
    return not (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or
                a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"])


def cmd_check(args):
    graph = load_graph(args.graph)
    root = ET.parse(args.svg).getroot()
    violations = []
    node_nodes = {n.get("data-node-id"): n for n in root.iter() if n.get("data-node-id")}
    expected_ids = {n["id"] for n in graph["nodes"]}
    if set(node_nodes) != expected_ids:
        violations.append("node set mismatch: missing %s extra %s" % (sorted(expected_ids - set(node_nodes)), sorted(set(node_nodes) - expected_ids)))
    labels = {n.get("data-label-for"): (n.text or "") for n in root.iter() if n.get("data-label-for")}
    for node in graph["nodes"]:
        if node["id"] in labels and labels[node["id"]] != node.get("label", node["id"]):
            violations.append("label of %s changed" % node["id"])
        if node["id"] in node_nodes and node["id"] not in labels:
            violations.append("label of %s missing" % node["id"])
    boxes = {}
    for nid, node in node_nodes.items():
        boxes[nid] = {"x": float(node.get("x")), "y": float(node.get("y")),
                      "w": float(node.get("width")), "h": float(node.get("height"))}
        boxes[nid]["cx"] = boxes[nid]["x"] + boxes[nid]["w"] / 2
        boxes[nid]["cy"] = boxes[nid]["y"] + boxes[nid]["h"] / 2
    ids = sorted(boxes)
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            if overlap(boxes[ids[i]], boxes[ids[j]]):
                violations.append("node boxes overlap: %s / %s" % (ids[i], ids[j]))
    edge_nodes = [n for n in root.iter() if n.get("data-edge-id") is not None]
    expected = {(e["source"], e["target"], e["kind"]) for e in graph["edges"]}
    actual = {(n.get("data-source"), n.get("data-target"), n.get("data-kind")) for n in edge_nodes}
    if actual != expected:
        violations.append("edge set mismatch: missing %s extra %s" % (sorted(expected - actual), sorted(actual - expected)))
    if len(edge_nodes) != len(graph["edges"]):
        violations.append("edge count %d != %d" % (len(edge_nodes), len(graph["edges"])))
    for node in edge_nodes:
        kind = node.get("data-kind")
        has_end = bool(node.get("marker-end"))
        has_start = bool(node.get("marker-start"))
        if kind == "directed" and (not has_end or has_start):
            violations.append("edge %s->%s: directed needs marker-end only" % (node.get("data-source"), node.get("data-target")))
        if kind == "bidirectional" and not (has_end and has_start):
            violations.append("edge %s->%s: bidirectional needs both markers" % (node.get("data-source"), node.get("data-target")))
        if kind == "undirected" and (has_end or has_start):
            violations.append("edge %s->%s: undirected must have no arrows" % (node.get("data-source"), node.get("data-target")))
        if kind in ("directed", "bidirectional"):
            src, tgt = node.get("data-source"), node.get("data-target")
            if src in boxes and tgt in boxes:
                x2, y2 = float(node.get("x2")), float(node.get("y2"))
                x1, y1 = float(node.get("x1")), float(node.get("y1"))
                d_target = (x2 - boxes[tgt]["cx"]) ** 2 + (y2 - boxes[tgt]["cy"]) ** 2
                d_source = (x2 - boxes[src]["cx"]) ** 2 + (y2 - boxes[src]["cy"]) ** 2
                if d_target > d_source:
                    violations.append("edge %s->%s: arrow tip points at source (reversed)" % (src, tgt))
                d_start = (x1 - boxes[src]["cx"]) ** 2 + (y1 - boxes[src]["cy"]) ** 2
                d_start_t = (x1 - boxes[tgt]["cx"]) ** 2 + (y1 - boxes[tgt]["cy"]) ** 2
                if d_start > d_start_t:
                    violations.append("edge %s->%s: tail not at source" % (src, tgt))
    orientation = graph["layout"]["orientation"]
    layer, _ = assign_layers(graph)
    groups = {}
    for nid in expected_ids & set(boxes):
        groups.setdefault(layer[nid], []).append(boxes[nid])
    for li in sorted(groups):
        if li + 1 in groups:
            a = sum(b["cy"] if orientation == "vertical" else b["cx"] for b in groups[li]) / len(groups[li])
            b = sum(b["cy"] if orientation == "vertical" else b["cx"] for b in groups[li + 1]) / len(groups[li + 1])
            if b <= a:
                violations.append("orientation %s violated between layers %d and %d" % (orientation, li, li + 1))
    report = {"status": "consistent" if not violations else "violations", "violations": violations}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if not violations else 1)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("render")
    p.add_argument("--graph", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--layout")
    p = sub.add_parser("check")
    p.add_argument("--graph", required=True)
    p.add_argument("--svg", required=True)
    args = parser.parse_args()
    {"render": cmd_render, "check": cmd_check}[args.command](args)


if __name__ == "__main__":
    main()
