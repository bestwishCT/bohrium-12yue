#!/usr/bin/env python3
"""Synthetic positive/negative regression for relayout.py (stdlib only)."""
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/relayout.py"
NS = "{http://www.w3.org/2000/svg}"


def graph(orientation="vertical"):
    return {
        "case_id": "synthetic-graph-001",
        "nodes": [{"id": "A", "label": "Ligand"}, {"id": "B", "label": "Receptor"},
                  {"id": "C", "label": "Kinase"}, {"id": "D", "label": "Response"}],
        "edges": [{"source": "A", "target": "B", "kind": "directed", "label": "binds"},
                  {"source": "B", "target": "C", "kind": "directed", "label": "activates"},
                  {"source": "C", "target": "D", "kind": "directed"},
                  {"source": "B", "target": "D", "kind": "bidirectional"},
                  {"source": "A", "target": "C", "kind": "undirected"}],
        "layout": {"orientation": orientation},
    }


def run(args, expected=0):
    done = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True)
    if done.returncode != expected:
        raise AssertionError("expected exit %d got %d: %s%s" % (expected, done.returncode, done.stdout, done.stderr))
    return json.loads(done.stdout)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def edge_lines(svg_path):
    root = ET.parse(svg_path).getroot()
    return [n for n in root.iter(NS + "line") if n.get("data-edge-id") is not None]


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="reg-", dir=ROOT) as tmp:
        work = Path(tmp)
        gv, gh = work / "v.json", work / "h.json"
        write(gv, graph("vertical"))
        write(gh, graph("horizontal"))
        sv, sh = work / "v.svg", work / "h.svg"
        run(["render", "--graph", str(gv), "--out", str(sv), "--layout", str(work / "v-layout.json")])
        run(["render", "--graph", str(gh), "--out", str(sh)])
        assert run(["check", "--graph", str(gv), "--svg", str(sv)])["status"] == "consistent"
        assert run(["check", "--graph", str(gh), "--svg", str(sh)])["status"] == "consistent"
        passed.append("vertical and horizontal renders pass full consistency check")

        layout = json.loads((work / "v-layout.json").read_text(encoding="utf-8"))
        assert layout["layers"]["A"] == 0 and layout["layers"]["D"] > layout["layers"]["B"]
        boxes = layout["nodes"]
        assert boxes["B"]["cy"] > boxes["A"]["cy"]  # vertical flow downward
        lines = edge_lines(sv)
        directed = [n for n in lines if n.get("data-kind") == "directed"]
        assert all(n.get("marker-end") and not n.get("marker-start") for n in directed)
        bi = [n for n in lines if n.get("data-kind") == "bidirectional"][0]
        assert bi.get("marker-end") and bi.get("marker-start")
        un = [n for n in lines if n.get("data-kind") == "undirected"][0]
        assert not un.get("marker-end") and not un.get("marker-start")
        passed.append("arrow markers exactly match relation kinds; layers flow in orientation direction")

        # reversed arrow: swap endpoints of a directed edge
        text = (work / "v.svg").read_text(encoding="utf-8")
        target = next(n for n in edge_lines(sv) if n.get("data-source") == "A" and n.get("data-target") == "B")
        old = 'x1="%s" y1="%s" x2="%s" y2="%s"' % (target.get("x1"), target.get("y1"), target.get("x2"), target.get("y2"))
        new = 'x1="%s" y1="%s" x2="%s" y2="%s"' % (target.get("x2"), target.get("y2"), target.get("x1"), target.get("y1"))
        assert old in text
        (work / "reversed.svg").write_text(text.replace(old, new, 1), encoding="utf-8")
        report = run(["check", "--graph", str(gv), "--svg", str(work / "reversed.svg")], 1)
        assert any("reversed" in v for v in report["violations"])
        passed.append("reversed arrow detected geometrically (tip at source)")

        # wrong kind attribute
        (work / "kind.svg").write_text(text.replace('data-kind="undirected"', 'data-kind="directed"', 1), encoding="utf-8")
        report = run(["check", "--graph", str(gv), "--svg", str(work / "kind.svg")], 1)
        assert any("edge set mismatch" in v or "directed needs" in v for v in report["violations"])
        passed.append("tampered relation kind detected")

        # deleted node
        deleted = re.sub(r'<rect[^>]*data-node-id="C"[^>]*/>', '', text)
        deleted = re.sub(r'<text[^>]*data-label-for="C"[^>]*>[^<]*</text>', '', deleted)
        (work / "deleted.svg").write_text(deleted, encoding="utf-8")
        report = run(["check", "--graph", str(gv), "--svg", str(work / "deleted.svg")], 1)
        assert any("node set mismatch" in v for v in report["violations"])
        passed.append("deleted node detected (no dropping content to fit)")

        # deleted edge
        deleted_edge = re.sub(r'<line[^>]*data-edge-id="2"[^>]*/>', '', text)
        (work / "deledge.svg").write_text(deleted_edge, encoding="utf-8")
        report = run(["check", "--graph", str(gv), "--svg", str(work / "deledge.svg")], 1)
        assert any("edge" in v for v in report["violations"])
        passed.append("deleted edge detected")

        # overlapping nodes: move D onto A
        box_a = boxes["A"]
        overlap_text = re.sub(r'(<rect[^>]*data-node-id="D"[^>]*x=")[\d.]+("[^>]*y=")[\d.]+',
                              lambda m: m.group(1) + str(box_a["x"]) + m.group(2) + str(box_a["y"]), text)
        (work / "overlap.svg").write_text(overlap_text, encoding="utf-8")
        report = run(["check", "--graph", str(gv), "--svg", str(work / "overlap.svg")], 1)
        assert any("overlap" in v for v in report["violations"])
        passed.append("overlapping node boxes detected")

        # label changed
        (work / "label.svg").write_text(text.replace(">Receptor<", ">Recepter<", 1), encoding="utf-8")
        report = run(["check", "--graph", str(gv), "--svg", str(work / "label.svg")], 1)
        assert any("label of B changed" in v for v in report["violations"])
        passed.append("changed label detected")

        write(work / "empty.json", {"nodes": [], "edges": [], "layout": {"orientation": "vertical"}})
        payload = run(["render", "--graph", str(work / "empty.json"), "--out", str(work / "e.svg")], 2)
        assert any("non-empty" in e for e in payload["errors"])
        bad = graph()
        bad["edges"][0]["target"] = "Z"
        write(work / "bad.json", bad)
        payload = run(["render", "--graph", str(work / "bad.json"), "--out", str(work / "b.svg")], 2)
        assert any("unknown node" in e for e in payload["errors"])
        loop = graph()
        loop["edges"].append({"source": "A", "target": "A", "kind": "directed"})
        write(work / "loop.json", loop)
        payload = run(["render", "--graph", str(work / "loop.json"), "--out", str(work / "l.svg")], 2)
        assert any("self-loop" in e for e in payload["errors"])
        passed.append("empty graph, unknown endpoint and self-loop rejected")

        cyclic = {"case_id": "c", "nodes": [{"id": "X", "label": "X"}, {"id": "Y", "label": "Y"}],
                  "edges": [{"source": "X", "target": "Y", "kind": "directed"}, {"source": "Y", "target": "X", "kind": "directed"}],
                  "layout": {"orientation": "vertical"}}
        write(work / "cyclic.json", cyclic)
        out = run(["render", "--graph", str(work / "cyclic.json"), "--out", str(work / "c.svg")])
        assert out["warnings"]
        assert run(["check", "--graph", str(work / "cyclic.json"), "--svg", str(work / "c.svg")])["status"] == "consistent"
        passed.append("cycle handled deterministically with warning, completeness kept")

        first = hashlib.sha256((work / "v.svg").read_bytes()).hexdigest()
        run(["render", "--graph", str(gv), "--out", str(sv)])
        assert first == hashlib.sha256((work / "v.svg").read_bytes()).hexdigest()
        passed.append("repeat render byte-identical (deterministic)")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
