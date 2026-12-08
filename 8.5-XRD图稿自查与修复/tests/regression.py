#!/usr/bin/env python3
"""Synthetic positive/negative regression for fix_figure.py (stdlib only).

Builds a dual-panel XRD package with known injected annotation errors, runs the
fixer, and asserts: exactly the injected errors are found/fixed, correct
elements are untouched, curve geometry is byte-identical, and the PNG is truly
regenerated from the fixed SVG (the synthetic package tool embeds the SVG hash).
"""
import hashlib
import json
import math
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/fix_figure.py"
NS = "{http://www.w3.org/2000/svg}"

AU = {"name": "Au film", "color": "#1f77b4", "pdf_card": "PDF#04-0784",
      "peaks": [{"two_theta": 38.18, "hkl": "(111)"}, {"two_theta": 44.39, "hkl": "(200)"}]}
AG = {"name": "Ag film", "color": "#d62728", "pdf_card": "PDF#04-0783",
      "peaks": [{"two_theta": 38.11, "hkl": "(111)"}, {"two_theta": 44.27, "hkl": "(200)"}]}


def px1(x):
    return 60 + (x - 10) / 70.0 * 300


def px2(x):
    return 420 + (x - 10) / 70.0 * 300


def curve_points(px, peaks):
    pts = []
    for i in range(141):
        x = 10 + i * 0.5
        y = 280.0
        for peak, height in zip(peaks, (200, 150)):
            y -= height * math.exp(-((x - peak) / 0.6) ** 2)
        pts.append("%.3f,%.3f" % (px(x), y))
    return " ".join(pts)


def build_svg():
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<svg xmlns="http://www.w3.org/2000/svg" width="760" height="360" viewBox="0 0 760 360">']
    parts.append('<polyline id="curve-au" points="%s" fill="none" stroke="#1f77b4" stroke-width="1.2"/>' % curve_points(px1, [38.18, 44.39]))
    parts.append('<polyline id="curve-ag" points="%s" fill="none" stroke="#d62728" stroke-width="1.2"/>' % curve_points(px2, [38.11, 44.27]))
    for px in (px1, px2):
        for value in (10, 30, 50, 70):
            parts.append('<text x="%.3f" y="320" font-size="10" text-anchor="middle">%d</text>' % (px(value), value))
    for x0 in (50, 410):
        for value, y in ((0, 300), (500, 170), (1000, 40)):
            parts.append('<text x="%d" y="%d" font-size="10" text-anchor="end">%d</text>' % (x0, y, value))
    parts.append('<text x="210" y="345" font-size="12" text-anchor="middle">2θ (deg)</text>')
    parts.append('<text x="600" y="345" font-size="12" text-anchor="middle">2θ (deg)</text>')
    parts.append('<text x="20" y="170" font-size="12">Intensity (a.u.)</text>')
    # panel 1 annotations: one wrong hkl, one wrong PDF card; name+swatch correct
    parts.append('<text id="p1-hkl-1" x="%.3f" y="70" font-size="10">(111)</text>' % px1(38.18))
    parts.append('<text id="p1-hkl-2" x="%.3f" y="110" font-size="10">(111)</text>' % px1(44.39))
    parts.append('<line id="p1-swatch" x1="250" y1="60" x2="270" y2="60" stroke="#1f77b4" stroke-width="3"/>')
    parts.append('<text id="p1-name" x="275" y="63" font-size="11">Au film</text>')
    parts.append('<text id="p1-pdf" x="275" y="77" font-size="9">PDF#04-9999</text>')
    # panel 2 annotations: wrong degree label, typo name, wrong swatch color; hkl+card correct
    parts.append('<text id="p2-deg-1" x="%.3f" y="70" font-size="10">38.5°</text>' % px2(38.11))
    parts.append('<text id="p2-hkl-2" x="%.3f" y="110" font-size="10">(200)</text>' % px2(44.27))
    parts.append('<line id="p2-swatch" x1="610" y1="60" x2="630" y2="60" stroke="#ff0000" stroke-width="3"/>')
    parts.append('<text id="p2-name" x="635" y="63" font-size="11">Ag flim</text>')
    parts.append('<text id="p2-pdf" x="635" y="77" font-size="9">PDF#04-0783</text>')
    parts.append('</svg>')
    return "\n".join(parts) + "\n"


def build_data():
    return {"case_id": "synthetic-xrd-001", "peak_match_tolerance": 2.0,
            "panels": [{"id": "left", "samples": [dict(AU, curve=[[10, 0], [80, 0]])]},
                       {"id": "right", "samples": [dict(AG, curve=[[10, 0], [80, 0]])]}]}


TOOL = '''#!/usr/bin/env python3
import hashlib, struct, sys, zlib
svg, png = sys.argv[1], sys.argv[2]
digest = hashlib.sha256(open(svg, "rb").read()).hexdigest().encode()
def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
raw = b"\\x00\\xff\\xff\\xff"
out = bytearray(b"\\x89PNG\\r\\n\\x1a\\n")
out += chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
out += chunk(b"tEXt", b"svg-sha256\\x00" + digest)
out += chunk(b"IDAT", zlib.compress(raw))
out += chunk(b"IEND", b"")
open(png, "wb").write(bytes(out))
'''


def build_package(path, with_tool=True):
    path.mkdir(parents=True, exist_ok=True)
    (path / "figure.svg").write_text(build_svg(), encoding="utf-8")
    (path / "data.json").write_text(json.dumps(build_data(), ensure_ascii=False, indent=2), encoding="utf-8")
    (path / "figure.png").write_bytes(b"\x89PNG\r\n\x1a\nSTALE-PLACEHOLDER")
    if with_tool:
        (path / "tools").mkdir(exist_ok=True)
        (path / "tools" / "svg2png.py").write_text(TOOL, encoding="utf-8")
    return path


def run(package, out_dir, expected=0):
    done = subprocess.run([sys.executable, str(SCRIPT), str(package), str(out_dir)], text=True, capture_output=True)
    if done.returncode != expected:
        raise AssertionError("expected exit %d got %d: %s%s" % (expected, done.returncode, done.stdout, done.stderr))
    return json.loads(done.stdout)


def png_hash(path):
    data = path.read_bytes()
    offset = 8
    while offset < len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        tag = data[offset + 4:offset + 8]
        if tag == b"tEXt":
            key, value = data[offset + 8:offset + 8 + length].split(b"\x00", 1)
            if key == b"svg-sha256":
                return value.decode()
        offset += 12 + length
    return None


def curve_strings(svg_path):
    tree = ET.parse(svg_path)
    return [n.get("points") for n in tree.iter(NS + "polyline")]


def texts_by_id(svg_path):
    tree = ET.parse(svg_path)
    return {n.get("id"): (n.text or "") for n in tree.iter(NS + "text") if n.get("id")}


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="reg-", dir=ROOT) as tmp:
        work = Path(tmp)
        package = build_package(work / "pkg")
        out = work / "out"
        payload = run(package, out)
        assert payload["status"] == "complete" and payload["issues_fixed"] == 5 and payload["unmatched"] == 0
        issues = json.loads((out / "issues.json").read_text(encoding="utf-8"))["issues"]
        by_element = {i["element"]: i for i in issues}
        assert set(by_element) == {"p1-hkl-2", "p1-pdf", "p2-deg-1", "p2-name", "p2-swatch"}, by_element.keys()
        assert by_element["p1-hkl-2"]["before"] == "(111)" and by_element["p1-hkl-2"]["after"] == "(200)"
        assert by_element["p1-pdf"]["after"] == "PDF#04-0784"
        assert by_element["p2-deg-1"]["after"] == "38.1°"
        assert by_element["p2-name"]["after"] == "Ag film"
        assert by_element["p2-swatch"]["before"] == "#ff0000" and by_element["p2-swatch"]["after"] == "#d62728"
        assert all("data.json" in i["basis"] for i in issues)
        passed.append("exactly the 5 injected errors found and fixed, each citing data.json")

        fixed_texts = texts_by_id(out / "figure.svg")
        assert fixed_texts["p1-hkl-1"] == "(111)" and fixed_texts["p2-hkl-2"] == "(200)"
        assert fixed_texts["p1-name"] == "Au film" and fixed_texts["p2-pdf"] == "PDF#04-0783"
        assert fixed_texts["p1-hkl-2"] == "(200)" and fixed_texts["p2-name"] == "Ag film"
        assert curve_strings(package / "figure.svg") == curve_strings(out / "figure.svg")
        passed.append("correct elements untouched (no false positives); curve points byte-identical")

        digest = hashlib.sha256((out / "figure.svg").read_bytes()).hexdigest()
        assert png_hash(out / "figure.png") == digest
        assert digest != hashlib.sha256((package / "figure.svg").read_bytes()).hexdigest()
        passed.append("figure.png regenerated from the FIXED svg (hash evidence), not the stale bitmap")

        # unmatched peak label far from any data peak: left unchanged, honestly reported
        pkg2 = build_package(work / "pkg2")
        svg = (pkg2 / "figure.svg").read_text(encoding="utf-8")
        svg = svg.replace("</svg>", '<text id="stray" x="%.3f" y="90" font-size="10">(220)</text>\n</svg>' % px1(60))
        (pkg2 / "figure.svg").write_text(svg, encoding="utf-8")
        out2 = work / "out2"
        run(pkg2, out2)
        report2 = json.loads((out2 / "issues.json").read_text(encoding="utf-8"))
        assert any(u["element"] == "stray" for u in report2["unmatched"])
        assert "stray" not in {i["element"] for i in report2["issues"]}
        assert texts_by_id(out2 / "figure.svg")["stray"] == "(220)"
        passed.append("label with no matching data peak is reported unmatched, never guessed")

        # missing / empty data.json: honest refusal
        pkg3 = build_package(work / "pkg3")
        (pkg3 / "data.json").unlink()
        payload = run(pkg3, work / "out3", expected=2)
        assert any("data.json" in e for e in payload["errors"])
        pkg4 = build_package(work / "pkg4")
        (pkg4 / "data.json").write_text('{"panels": []}', encoding="utf-8")
        payload = run(pkg4, work / "out4", expected=2)
        assert any("no panels" in e for e in payload["errors"])
        passed.append("missing or empty data.json rejected: no fix without a basis")

        # tool absent: partial status, no fake PNG
        pkg5 = build_package(work / "pkg5", with_tool=False)
        out5 = work / "out5"
        payload = run(pkg5, out5)
        assert payload["status"] == "partial" and payload["png_status"] == "failed"
        assert not (out5 / "figure.png").exists()
        result5 = json.loads((out5 / "result.json").read_text(encoding="utf-8"))
        assert result5["files"]["figure_png"] is None
        assert any("NOT regenerated" in w for w in json.loads((out5 / "issues.json").read_text(encoding="utf-8"))["warnings"])
        assert (out5 / "figure.svg").is_file()
        passed.append("missing converter reported honestly as partial; SVG fixes still delivered")

        # tool fails: honest failure detail
        pkg6 = build_package(work / "pkg6")
        (pkg6 / "tools" / "svg2png.py").write_text("import sys\nsys.stderr.write('boom')\nsys.exit(1)\n", encoding="utf-8")
        out6 = work / "out6"
        payload = run(pkg6, out6)
        assert payload["status"] == "partial" and not (out6 / "figure.png").exists()
        passed.append("failing converter cannot produce a fake pass")

        first = hashlib.sha256((out / "issues.json").read_bytes()).hexdigest()
        run(package, out)
        assert first == hashlib.sha256((out / "issues.json").read_bytes()).hexdigest()
        passed.append("repeat run byte-identical (deterministic)")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
