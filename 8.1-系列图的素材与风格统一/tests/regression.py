#!/usr/bin/env python3
"""Synthetic positive/negative regression for style_series.py (stdlib only)."""
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/style_series.py"


def case():
    return {
        "case_id": "synthetic-series-001",
        "reference_style": {
            "palette": {"reactor": "#1f77b4", "pump": "#d62728", "tank": "#2ca02c"},
            "shapes": {"pump": "circle"},
            "font_family": "Arial",
            "font_size": {"title": 14, "label": 10},
            "stroke_width": 1.5,
        },
        "assets": [
            {"asset_id": "pump-01", "object_type": "pump", "stage": "feed"},
            {"asset_id": "reactor-01", "object_type": "reactor", "stage": "reaction"},
        ],
    }


def scene(figure_id, extra=None, locked=None):
    objects = [
        {"id": "r1", "type": "reactor", "label": "R-101", "x": 60, "y": 40, "asset_id": "reactor-01"},
        {"id": "p1", "type": "pump", "label": "P-101", "x": 25, "y": 40, "asset_id": "pump-01"},
        {"id": "t1", "type": "tank", "label": "T-101", "x": 95, "y": 40},
    ]
    if extra:
        objects.append(extra)
    return {"figure_id": figure_id, "title": "Stage %s" % figure_id, "width_mm": 120, "height_mm": 80,
            "objects": objects, "links": [{"from": "p1", "to": "r1"}, {"from": "r1", "to": "t1"}],
            "locked": locked or []}


def run(args, expected=0):
    done = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True)
    if done.returncode != expected:
        raise AssertionError("expected exit %d got %d: %s%s" % (expected, done.returncode, done.stdout, done.stderr))
    return json.loads(done.stdout)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="reg-", dir=ROOT) as tmp:
        work = Path(tmp)
        write(work / "case.json", case())
        profile = work / "profile.json"
        out = run(["profile", "--case", str(work / "case.json"), "--out", str(profile)])
        assert out["types"] == 3 and out["assets"] == 2
        prof = json.loads(profile.read_text(encoding="utf-8"))
        assert prof["palette"]["reactor"] == "#1f77b4" and prof["font_family"] == "Arial"
        passed.append("profile extraction normalizes palette, font, stroke and asset mapping")

        scenes, svgs = [], []
        for fid in ("fig1", "fig2"):
            sp, vp = work / ("%s.json" % fid), work / ("%s.svg" % fid)
            write(sp, scene(fid))
            run(["render", "--scene", str(sp), "--profile", str(profile), "--out", str(vp)])
            scenes += [str(sp), str(vp)]
        report = run(["check", "--profile", str(profile), "--pairs", *scenes])
        assert report["status"] == "consistent"
        svg1 = (work / "fig1.svg").read_text(encoding="utf-8")
        assert 'data-asset="pump-01"' in svg1 and 'fill="#1f77b4"' in svg1 and 'font-family="Arial"' in svg1
        assert svg1.count("data-object-id=") == 3
        passed.append("two figures rendered from one profile pass consistency check (colors/font/assets)")

        # a newly added figure reuses the same profile and asset mapping
        sp3, vp3 = work / "fig3.json", work / "fig3.svg"
        write(sp3, scene("fig3", extra={"id": "p2", "type": "pump", "label": "P-102", "x": 25, "y": 62, "asset_id": "pump-01"}))
        run(["render", "--scene", str(sp3), "--profile", str(profile), "--out", str(vp3)])
        report = run(["check", "--profile", str(profile), "--pairs", str(sp3), str(vp3)])
        assert report["status"] == "consistent"
        passed.append("newly added figure reuses confirmed profile and assets")

        bad = scene("bad", extra={"id": "x1", "type": "unknown-type", "label": "X", "x": 50, "y": 60})
        write(work / "bad.json", bad)
        payload = run(["render", "--scene", str(work / "bad.json"), "--profile", str(profile), "--out", str(work / "bad.svg")], 2)
        assert any("not in confirmed palette" in e for e in payload["errors"])
        passed.append("object type outside confirmed palette rejected (no invented style)")

        misuse = scene("misuse")
        misuse["objects"][0]["asset_id"] = "pump-01"  # pump asset on a reactor
        write(work / "misuse.json", misuse)
        payload = run(["render", "--scene", str(work / "misuse.json"), "--profile", str(profile), "--out", str(work / "misuse.svg")], 2)
        assert any("asset misuse" in e for e in payload["errors"])
        passed.append("asset-to-object-type mismatch rejected")

        write(work / "empty.json", {"figure_id": "empty", "objects": []})
        payload = run(["render", "--scene", str(work / "empty.json"), "--profile", str(profile), "--out", str(work / "empty.svg")], 2)
        assert any("non-empty" in e for e in payload["errors"])
        passed.append("empty scene rejected honestly")

        # tampered svg: off-palette color
        tampered = (work / "fig1.svg").read_text(encoding="utf-8").replace('fill="#1f77b4"', 'fill="#ff00ff"', 1)
        (work / "tampered.svg").write_text(tampered, encoding="utf-8")
        report = run(["check", "--profile", str(profile), "--pairs", str(work / "fig1.json"), str(work / "tampered.svg")], 1)
        assert any("off-palette" in v for v in report["violations"])
        passed.append("off-palette color detected by check")

        # tampered svg: foreign font
        tampered = (work / "fig1.svg").read_text(encoding="utf-8").replace('font-family="Arial"', 'font-family="Comic Sans"', 1)
        (work / "font.svg").write_text(tampered, encoding="utf-8")
        report = run(["check", "--profile", str(profile), "--pairs", str(work / "fig1.json"), str(work / "font.svg")], 1)
        assert any("font" in v for v in report["violations"])
        passed.append("foreign font detected by check")

        # tampered svg: deleted node
        tampered = (work / "fig1.svg").read_text(encoding="utf-8")
        import re
        tampered = re.sub(r'<rect[^>]*data-object-id="t1"[^>]*/>', '', tampered)
        (work / "deleted.svg").write_text(tampered, encoding="utf-8")
        report = run(["check", "--profile", str(profile), "--pairs", str(work / "fig1.json"), str(work / "deleted.svg")], 1)
        assert any("id set mismatch" in v for v in report["violations"])
        passed.append("deleted object detected (node count preserved)")

        # locked region modified between baseline and current
        sp_locked = work / "locked.json"
        write(sp_locked, scene("fig2", locked=["r1"]))
        tampered = (work / "fig2.svg").read_text(encoding="utf-8").replace('data-object-id="r1"', 'data-object-id="r1" transform="translate(5,5)"', 1)
        (work / "locked-mod.svg").write_text(tampered, encoding="utf-8")
        report = run(["check", "--profile", str(profile), "--pairs", str(sp_locked), str(work / "locked-mod.svg"),
                      "--baseline", str(work / "fig2.svg")], 1)
        assert any("locked object r1 was modified" in v for v in report["violations"])
        passed.append("locked object modification detected against baseline")

        # locked label text changed
        tampered = (work / "fig2.svg").read_text(encoding="utf-8").replace(">R-101<", ">R-999<", 1)
        (work / "locked-label.svg").write_text(tampered, encoding="utf-8")
        report = run(["check", "--profile", str(profile), "--pairs", str(sp_locked), str(work / "locked-label.svg"),
                      "--baseline", str(work / "fig2.svg")], 1)
        assert any("locked label" in v for v in report["violations"])
        passed.append("locked label text change detected")

        first = hashlib.sha256((work / "fig1.svg").read_bytes()).hexdigest()
        run(["render", "--scene", str(work / "fig1.json"), "--profile", str(profile), "--out", str(work / "fig1.svg")])
        assert first == hashlib.sha256((work / "fig1.svg").read_bytes()).hexdigest()
        passed.append("repeat render byte-identical (deterministic)")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
