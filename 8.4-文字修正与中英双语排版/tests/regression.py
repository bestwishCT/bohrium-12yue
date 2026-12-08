#!/usr/bin/env python3
"""Synthetic positive/negative regression for relabel.py (stdlib only)."""
import hashlib
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/relabel.py"
NS = "{http://www.w3.org/2000/svg}"

BASE = '''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80" viewBox="0 0 120 80">
<rect id="bg" x="0" y="0" width="120" height="80" fill="#ffffff"/>
<rect id="box1" x="10" y="10" width="30" height="18" fill="#eef3fa" stroke="#000000"/>
<text id="t1" x="25" y="40" font-size="3.5" text-anchor="middle">Reactr</text>
<text id="t2" x="80" y="40" font-size="3.5" text-anchor="middle">Pump</text>
<text id="t3" x="25" y="65" font-size="3.5" text-anchor="middle">High-pressure reactor</text>
</svg>
'''


def labels(lang="en", reps=None):
    if reps is None:
        reps = [{"element_id": "t1", "zh": "反应堆", "en": "Reactor"},
                {"element_id": "t2", "zh": "泵 P-101", "en": "Pump P-101"}]
    return {"case_id": "synthetic-labels-001", "target_language": lang,
            "font": {"family": "Arial", "size_pt": 10}, "replacements": reps}


def run(args, expected=0):
    done = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True)
    if done.returncode != expected:
        raise AssertionError("expected exit %d got %d: %s%s" % (expected, done.returncode, done.stdout, done.stderr))
    return json.loads(done.stdout)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def text_of(svg, element_id):
    for node in ET.parse(svg).getroot().iter():
        if node.get("id") == element_id:
            tspans = [c for c in node if c.tag == NS + "tspan"]
            if tspans:
                return [t.text for t in tspans]
            return node.text
    raise AssertionError("missing " + element_id)


def canon_non_targets(svg, ids):
    root = ET.parse(svg).getroot()
    out = []
    for node in root.iter():
        if node is root or node.get("id") in ids:
            continue
        if any(p.get("id") in ids for p in root.iter() if node in list(p.iter())):
            continue
        out.append(ET.tostring(node, encoding="unicode"))
    return out


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="reg-", dir=ROOT) as tmp:
        work = Path(tmp)
        base = work / "base.svg"
        base.write_text(BASE, encoding="utf-8")

        en = work / "en.json"
        write(en, labels("en"))
        out_en = work / "out_en"
        payload = run(["apply", "--svg", str(base), "--labels", str(en), "--out", str(out_en)])
        assert payload["non_target_preserved"]
        assert text_of(out_en / "figure.svg", "t1") == "Reactor"
        assert text_of(out_en / "figure.svg", "t2") == "Pump P-101"
        assert text_of(out_en / "figure.svg", "t3") == "High-pressure reactor"
        assert run(["check", "--svg", str(out_en / "figure.svg"), "--labels", str(en), "--original", str(base)])["status"] == "consistent"
        passed.append("English correction: exact replacements, non-target text/graphics preserved, check passes")

        zh = work / "zh.json"
        write(zh, labels("zh"))
        out_zh = work / "out_zh"
        run(["apply", "--svg", str(base), "--labels", str(zh), "--out", str(out_zh)])
        assert text_of(out_zh / "figure.svg", "t1") == "反应堆"
        assert run(["check", "--svg", str(out_zh / "figure.svg"), "--labels", str(zh), "--original", str(base)])["status"] == "consistent"
        passed.append("Chinese version renders CJK labels verbatim")

        bi = work / "bi.json"
        write(bi, labels("bilingual"))
        out_bi = work / "out_bi"
        run(["apply", "--svg", str(base), "--labels", str(bi), "--out", str(out_bi)])
        assert text_of(out_bi / "figure.svg", "t1") == ["反应堆", "Reactor"]
        assert run(["check", "--svg", str(out_bi / "figure.svg"), "--labels", str(bi), "--original", str(base)])["status"] == "consistent"
        passed.append("bilingual version: zh line then en line, both verbatim")

        long_rep = [{"element_id": "t3", "zh": "高压催化反应器", "en": "High-pressure catalytic reactor", "max_width_mm": 20}]
        write(work / "long.json", labels("en", long_rep))
        out_long = work / "out_long"
        run(["apply", "--svg", str(base), "--labels", str(work / "long.json"), "--out", str(out_long)])
        report = json.loads((out_long / "label_report.json").read_text(encoding="utf-8"))
        entry = report["replacements"][0]
        assert entry["fit"] in ("shrunk", "wrapped")
        lines = text_of(out_long / "figure.svg", "t3")
        joined = " ".join(lines) if isinstance(lines, list) else lines
        assert joined == "High-pressure catalytic reactor"  # no qualifier dropped
        assert run(["check", "--svg", str(out_long / "figure.svg"), "--labels", str(work / "long.json"), "--original", str(base)])["status"] == "consistent"
        passed.append("long label shrunk/wrapped to fit WITHOUT dropping scientific qualifiers")

        bad = labels("en", [{"element_id": "t1", "zh": "反应堆"}])
        write(work / "bad.json", bad)
        payload = run(["apply", "--svg", str(base), "--labels", str(work / "bad.json"), "--out", str(work / "b1")], 2)
        assert any("missing en" in e for e in payload["errors"])
        write(work / "bad2.json", labels("en", [{"element_id": "ghost", "en": "X"}]))
        payload = run(["apply", "--svg", str(base), "--labels", str(work / "bad2.json"), "--out", str(work / "b2")], 2)
        assert any("not found" in e for e in payload["errors"])
        write(work / "bad3.json", labels("en", []))
        payload = run(["apply", "--svg", str(base), "--labels", str(work / "bad3.json"), "--out", str(work / "b3")], 2)
        assert any("non-empty" in e for e in payload["errors"])
        write(work / "bad4.json", labels("fr"))
        payload = run(["apply", "--svg", str(base), "--labels", str(work / "bad4.json"), "--out", str(work / "b4")], 2)
        assert any("target_language" in e for e in payload["errors"])
        passed.append("missing translation, unknown target, empty list, unsupported language rejected")

        # CJK leaked into English output
        tampered = (out_en / "figure.svg").read_text(encoding="utf-8").replace(">Reactor<", ">反应堆<", 1)
        (work / "cjk.svg").write_text(tampered, encoding="utf-8")
        report = run(["check", "--svg", str(work / "cjk.svg"), "--labels", str(en)], 1)
        assert any("CJK found in English" in v for v in report["violations"])
        passed.append("language purity: CJK in required-English output detected")

        # truncated qualifier
        tampered = (out_en / "figure.svg").read_text(encoding="utf-8").replace(">Pump P-101<", ">Pump<", 1)
        (work / "trunc.svg").write_text(tampered, encoding="utf-8")
        report = run(["check", "--svg", str(work / "trunc.svg"), "--labels", str(en)], 1)
        assert any("not verbatim" in v for v in report["violations"])
        passed.append("truncated/altered label detected (verbatim requirement)")

        # non-target graphic modified
        tampered = (out_en / "figure.svg").read_text(encoding="utf-8").replace('fill="#eef3fa"', 'fill="#ff0000"', 1)
        (work / "nontarget.svg").write_text(tampered, encoding="utf-8")
        report = run(["check", "--svg", str(work / "nontarget.svg"), "--labels", str(en), "--original", str(base)], 1)
        assert any("non-target" in v for v in report["violations"])
        passed.append("non-target graphic modification detected against original")

        # overlapping labels
        tampered = (out_en / "figure.svg").read_text(encoding="utf-8").replace('<text id="t2" x="80" y="40"', '<text id="t2" x="25" y="40"', 1)
        (work / "overlap.svg").write_text(tampered, encoding="utf-8")
        report = run(["check", "--svg", str(work / "overlap.svg"), "--labels", str(en)], 1)
        assert any("label overlap" in v for v in report["violations"])
        # label over graphic
        tampered = (out_en / "figure.svg").read_text(encoding="utf-8").replace('<text id="t1" x="25" y="40"', '<text id="t1" x="25" y="20"', 1)
        (work / "overgfx.svg").write_text(tampered, encoding="utf-8")
        report = run(["check", "--svg", str(work / "overgfx.svg"), "--labels", str(en)], 1)
        assert any("overlaps a graphic" in v for v in report["violations"])
        passed.append("label-label and label-graphic overlap detected")

        # language flip guard: zh output checked against en requirement
        report = run(["check", "--svg", str(out_zh / "figure.svg"), "--labels", str(en)], 1)
        assert any("CJK found in English" in v for v in report["violations"])
        passed.append("unauthorized language flip caught by check")

        first = hashlib.sha256((out_en / "figure.svg").read_bytes()).hexdigest()
        run(["apply", "--svg", str(base), "--labels", str(en), "--out", str(out_en)])
        assert first == hashlib.sha256((out_en / "figure.svg").read_bytes()).hexdigest()
        passed.append("repeat apply byte-identical (deterministic)")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
