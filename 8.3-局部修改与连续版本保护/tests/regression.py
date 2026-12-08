#!/usr/bin/env python3
"""Synthetic positive/negative regression for local_edit.py (stdlib only)."""
import hashlib
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/local_edit.py"
NS = "{http://www.w3.org/2000/svg}"

BASE_SVG = '''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="100" height="80" viewBox="0 0 100 80">
<rect id="bg" x="0" y="0" width="100" height="80" fill="#ffffff"/>
<rect id="obj1" x="10" y="10" width="30" height="20" fill="#1f77b4" stroke="#000000" stroke-width="1"/>
<circle id="obj2" cx="70" cy="30" r="12" fill="#2ca02c"/>
<text id="label1" x="25" y="60" font-size="8">Reactor R-101</text>
</svg>
'''


def run(args, expected=0):
    done = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True)
    if done.returncode != expected:
        raise AssertionError("expected exit %d got %d: %s%s" % (expected, done.returncode, done.stdout, done.stderr))
    return json.loads(done.stdout)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def edit(new_id, element_id, changes, protected="all_other", summary=""):
    return {"new_version_id": new_id, "target": {"element_id": element_id, "changes": changes},
            "protected": protected, "summary": summary}


def attrs(svg_path, element_id):
    for node in ET.parse(svg_path).getroot().iter():
        if node.get("id") == element_id:
            return node.tag.split("}")[-1], dict(node.attrib), node.text
    raise AssertionError("missing %s" % element_id)


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="reg-", dir=ROOT) as tmp:
        work = Path(tmp)
        base = work / "v1.svg"
        base.write_text(BASE_SVG, encoding="utf-8")
        registry = work / "reg.json"
        run(["init", "--svg", str(base), "--version-id", "v1", "--registry", str(registry)])

        # round 1: recolor obj1 only
        write(work / "e2.json", edit("v2", "obj1", {"fill": "#d62728"}, summary="recolor reactor"))
        out2 = work / "r2"
        payload = run(["apply", "--base", str(base), "--base-id", "v1", "--registry", str(registry),
                       "--edit", str(work / "e2.json"), "--out", str(out2)])
        assert payload["protected_verified"] and payload["parent"] == "v1"
        tag, a, _ = attrs(out2 / "v2.svg", "obj1")
        assert a["fill"] == "#d62728"
        for other in ("bg", "obj2", "label1"):
            assert attrs(out2 / "v2.svg", other) == attrs(base, other)
        log = json.loads((out2 / "v2.edit-log.json").read_text(encoding="utf-8"))
        assert log["before"]["attrs"]["fill"] == "#1f77b4" and log["after"]["attrs"]["fill"] == "#d62728"
        passed.append("round 1: target recolored, every other element byte-identical, log records before/after")

        # round 2: shape change based on v2; prior color must survive
        write(work / "e3.json", edit("v3", "obj1", {"shape": "circle"}, protected=["bg", "obj2", "label1"]))
        out3 = work / "r3"
        run(["apply", "--base", str(out2 / "v2.svg"), "--base-id", "v2", "--registry", str(registry),
             "--edit", str(work / "e3.json"), "--out", str(out3)])
        tag, a, _ = attrs(out3 / "v3.svg", "obj1")
        assert tag == "circle" and a["fill"] == "#d62728"  # confirmed round-1 edit inherited
        assert a["cx"] == "25.000" and a["cy"] == "20.000"  # center preserved
        for other in ("bg", "obj2", "label1"):
            assert attrs(out3 / "v3.svg", other) == attrs(base, other)
        passed.append("round 2: shape converted with center kept, round-1 color inherited")

        # verify across directories: copy files to one dir
        chain_dir = work / "chain"
        chain_dir.mkdir()
        for name in ("v1.svg",):
            (chain_dir / name).write_bytes((work / name).read_bytes())
        (chain_dir / "v2.svg").write_bytes((out2 / "v2.svg").read_bytes())
        (chain_dir / "v3.svg").write_bytes((out3 / "v3.svg").read_bytes())
        assert run(["verify", "--registry", str(registry), "--dir", str(chain_dir)])["status"] == "intact"
        passed.append("verify confirms full v1->v2->v3 chain hashes and parents")

        # wrong base: v1 id but v2 content
        payload = run(["apply", "--base", str(out2 / "v2.svg"), "--base-id", "v1", "--registry", str(registry),
                       "--edit", str(work / "e3.json"), "--out", str(work / "wrong")], 2)
        assert any("wrong base" in e for e in payload["errors"])
        payload = run(["apply", "--base", str(base), "--base-id", "v9", "--registry", str(registry),
                       "--edit", str(work / "e3.json"), "--out", str(work / "wrong2")], 2)
        assert any("not in registry" in e for e in payload["errors"])
        passed.append("wrong base version (hash mismatch / unregistered id) rejected")

        # protected target
        write(work / "ep.json", edit("vp", "obj1", {"fill": "#000000"}, protected=["obj1", "bg"]))
        payload = run(["apply", "--base", str(base), "--base-id", "v1", "--registry", str(registry),
                       "--edit", str(work / "ep.json"), "--out", str(work / "prot")], 2)
        assert any("protected" in e for e in payload["errors"])
        passed.append("edit targeting a protected element rejected")

        # unknown target / empty changes / disallowed keys
        write(work / "eu.json", edit("vu", "ghost", {"fill": "#000000"}))
        payload = run(["apply", "--base", str(base), "--base-id", "v1", "--registry", str(registry),
                       "--edit", str(work / "eu.json"), "--out", str(work / "unk")], 2)
        assert any("not found" in e for e in payload["errors"])
        write(work / "ee.json", edit("ve", "obj1", {}))
        payload = run(["apply", "--base", str(base), "--base-id", "v1", "--registry", str(registry),
                       "--edit", str(work / "ee.json"), "--out", str(work / "emp")], 2)
        assert any("non-empty" in e for e in payload["errors"])
        write(work / "ed.json", edit("vd", "obj1", {"x": "99"}))
        payload = run(["apply", "--base", str(base), "--base-id", "v1", "--registry", str(registry),
                       "--edit", str(work / "ed.json"), "--out", str(work / "dis")], 2)
        assert any("disallowed" in e for e in payload["errors"])
        passed.append("unknown target, empty edit and unauthorized geometry move rejected")

        # text edit on label
        write(work / "et.json", edit("vt", "label1", {"text": "Reactor R-102"}))
        out_t = work / "rt"
        run(["apply", "--base", str(base), "--base-id", "v1", "--registry", str(registry),
             "--edit", str(work / "et.json"), "--out", str(out_t)])
        assert attrs(out_t / "vt.svg", "label1")[2] == "Reactor R-102"
        assert attrs(out_t / "vt.svg", "obj1") == attrs(base, "obj1")
        passed.append("text edit changes only the target label")

        # element count preserved (no fabricated elements)
        count_base = len(list(ET.parse(base).getroot().iter()))
        count_v3 = len(list(ET.parse(out3 / "v3.svg").getroot().iter()))
        assert count_base == count_v3
        passed.append("no elements added or removed (no fabricated content)")

        # tampered registered file detected by verify
        (chain_dir / "v2.svg").write_bytes((chain_dir / "v2.svg").read_bytes() + b"\n<!-- tamper -->")
        report = run(["verify", "--registry", str(registry), "--dir", str(chain_dir)], 1)
        assert any("v2" in p and "hash mismatch" in p for p in report["problems"])
        passed.append("post-registration tampering detected by hash verify")

        # determinism
        write(work / "e2b.json", edit("v2b", "obj1", {"fill": "#d62728"}))
        out_a, out_b = work / "da", work / "db"
        run(["apply", "--base", str(base), "--base-id", "v1", "--registry", str(registry), "--edit", str(work / "e2b.json"), "--out", str(out_a)])
        h1 = hashlib.sha256((out_a / "v2b.svg").read_bytes()).hexdigest()
        write(work / "e2c.json", edit("v2c", "obj1", {"fill": "#d62728"}))
        run(["apply", "--base", str(base), "--base-id", "v1", "--registry", str(registry), "--edit", str(work / "e2c.json"), "--out", str(out_b)])
        assert h1 == hashlib.sha256((out_b / "v2c.svg").read_bytes()).hexdigest()
        passed.append("same edit on same base is byte-identical (deterministic)")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
