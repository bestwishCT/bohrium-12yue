#!/usr/bin/env python3
"""Synthetic positive/negative regression for digitize.py (stdlib only).

Builds chart PNGs with a local encoder, digitizes them, and asserts recovered
values against the known synthetic truth within pixel-quantization tolerance.
"""
import csv
import hashlib
import json
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/digitize.py"
NS = "{http://www.w3.org/2000/svg}"
W, H = 600, 400
BOX = {"x0": 60, "y0": 20, "x1": 560, "y1": 380}
RED = (214, 39, 40)     # #d62728
BLUE = (31, 119, 180)   # #1f77b4


def encode_png(path, canvas):
    raw = bytearray()
    for y in range(H):
        raw.append(0)
        for x in range(W):
            raw.extend(canvas[y][x])
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    out = bytearray(b"\x89PNG\r\n\x1a\n")
    out += chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
    out += chunk(b"IDAT", zlib.compress(bytes(raw), 6))
    out += chunk(b"IEND", b"")
    path.write_bytes(bytes(out))


def blank():
    return [[(255, 255, 255) for _ in range(W)] for _ in range(H)]


def stamp(canvas, px, py, color, thick=1):
    for dy in range(-thick, thick + 1):
        for dx in range(-thick, thick + 1):
            x, y = px + dx, py + dy
            if 0 <= x < W and 0 <= y < H:
                canvas[y][x] = color


def draw_line(canvas, p0, p1, color, thick=1):
    steps = int(max(abs(p1[0] - p0[0]), abs(p1[1] - p0[1]), 1))
    for i in range(steps + 1):
        t = i / steps
        stamp(canvas, round(p0[0] + (p1[0] - p0[0]) * t), round(p0[1] + (p1[1] - p0[1]) * t), color, thick)


def px_of(x):
    return BOX["x0"] + x / 10.0 * (BOX["x1"] - BOX["x0"])


def py_linear(y):
    return BOX["y1"] - y / 100.0 * (BOX["y1"] - BOX["y0"])


def meta(**overrides):
    base = {
        "case_id": "synthetic-digitize-001",
        "plot_box": BOX,
        "x_axis": {"type": "linear", "min": 0, "max": 10, "name": "Time (h)", "ticks": [0, 2, 4, 6, 8, 10]},
        "y_axis": {"type": "linear", "min": 0, "max": 100, "name": "Capacity (mAh/g)", "ticks": [0, 20, 40, 60, 80, 100]},
        "series": [{"name": "A", "color": "#d62728", "kind": "line"},
                   {"name": "B", "color": "#1f77b4", "kind": "bar"}],
    }
    base.update(overrides)
    return base


def draw_chart(canvas):
    pts = [(px_of(x), py_linear(10 * x)) for x in range(11)]
    for p0, p1 in zip(pts, pts[1:]):
        draw_line(canvas, p0, p1, RED, 1)
    for center, value in ((2, 30), (5, 60), (8, 90)):
        cx = px_of(center)
        half = 0.5 / 10.0 * (BOX["x1"] - BOX["x0"]) / 2.0
        top = py_linear(value)
        for x in range(round(cx - half), round(cx + half) + 1):
            for y in range(round(top), BOX["y1"]):
                canvas[y][x] = BLUE


def run(image, m, out_dir, expected=0):
    out_dir.mkdir(parents=True, exist_ok=True)
    meta_path = out_dir / "meta.json"
    meta_path.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    done = subprocess.run([sys.executable, str(SCRIPT), str(image), str(meta_path), str(out_dir)],
                          text=True, capture_output=True)
    if done.returncode != expected:
        raise AssertionError("expected exit %d got %d: %s%s" % (expected, done.returncode, done.stdout, done.stderr))
    return json.loads(done.stdout)


def read_data(out_dir):
    with open(out_dir / "data.csv", newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        rows = [(r[0], float(r[1]), float(r[2])) for r in reader]
    return header, rows


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="reg-", dir=ROOT) as tmp:
        work = Path(tmp)
        chart = work / "chart.png"
        canvas = blank()
        draw_chart(canvas)
        encode_png(chart, canvas)

        out = work / "pos"
        run(chart, meta(), out)
        header, rows = read_data(out)
        assert header == ["series", "x", "y"]
        line_rows = [(x, y) for name, x, y in rows if name == "A"]
        bar_rows = sorted((x, y) for name, x, y in rows if name == "B")
        assert len(line_rows) > 400
        assert abs(line_rows[0][0] - 0.0) < 0.05 and abs(line_rows[-1][0] - 10.0) < 0.05
        for x, y in line_rows:
            assert abs(y - 10 * x) <= 1.5, (x, y)
        assert len(bar_rows) == 3
        for (x, y), (cx, cy) in zip(bar_rows, ((2, 30), (5, 60), (8, 90))):
            assert abs(x - cx) <= 0.15 and abs(y - cy) <= 1.5, (x, y, cx, cy)
        passed.append("linear axes: line y=10x and three bars recovered within pixel tolerance")

        svg_text = (out / "figure.svg").read_text(encoding="utf-8")
        assert "<image" not in svg_text, "bitmap must not be embedded"
        tree = ET.parse(out / "figure.svg")
        texts = [node.text for node in tree.iter(NS + "text")]
        assert "Time (h)" in texts and "Capacity (mAh/g)" in texts and "A" in texts and "B" in texts
        assert "20" in texts and "100" in texts
        polylines = [n for n in tree.iter(NS + "polyline") if n.get("data-series") == "A"]
        assert len(polylines) == 1 and len(polylines[0].get("points").split()) == len(line_rows)
        rects = [n for n in tree.iter(NS + "rect") if n.get("data-series") == "B"]
        assert len(rects) == 3
        for rect, (x, y) in zip(sorted(rects, key=lambda r: float(r.get("data-x"))), bar_rows):
            assert abs(float(rect.get("data-y")) - y) < 1e-6
        passed.append("figure.svg is truly editable: text nodes, vector polyline/rects, no embedded bitmap")

        # log y axis
        log_canvas = blank()
        import math
        def py_log(v):
            return BOX["y1"] - (math.log10(v) - 0) / 3.0 * (BOX["y1"] - BOX["y0"])
        pts = [(px_of(x), py_log(10.0 ** x)) for x in range(4)]
        for p0, p1 in zip(pts, pts[1:]):
            draw_line(log_canvas, p0, p1, RED, 1)
        log_img = work / "log.png"
        encode_png(log_img, log_canvas)
        log_meta = meta(y_axis={"type": "log", "min": 1, "max": 1000, "name": "Intensity (a.u.)"},
                        series=[{"name": "A", "color": "#d62728", "kind": "line"}])
        out_log = work / "log"
        run(log_img, log_meta, out_log)
        _, log_rows = read_data(out_log)
        for target_x in (0, 1, 2, 3):
            near = min(log_rows, key=lambda r: abs(r[1] - target_x))
            truth = 10.0 ** target_x
            assert abs(near[2] - truth) / truth <= 0.06, (target_x, near, truth)
        passed.append("log y axis calibration recovered decade values within 6%")

        # fraction y axis
        frac_canvas = blank()
        for frac, x0, x1 in ((0.25, 1, 4), (0.75, 6, 9)):
            py = BOX["y1"] - frac * (BOX["y1"] - BOX["y0"])
            draw_line(frac_canvas, (px_of(x0), py), (px_of(x1), py), RED, 1)
        frac_img = work / "frac.png"
        encode_png(frac_img, frac_canvas)
        frac_meta = meta(y_axis={"type": "fraction", "name": "Normalized height"},
                         series=[{"name": "A", "color": "#d62728", "kind": "line"}])
        out_frac = work / "frac"
        run(frac_img, frac_meta, out_frac)
        _, frac_rows = read_data(out_frac)
        values = sorted({round(y, 2) for _, _, y in frac_rows})
        assert any(abs(v - 0.25) <= 0.01 for v in values) and any(abs(v - 0.75) <= 0.01 for v in values)
        passed.append("fraction-of-box-height y axis returns 0.25/0.75 as drawn")

        # blank image: honest failure
        blank_img = work / "blank.png"
        encode_png(blank_img, blank())
        payload = run(blank_img, meta(), work / "blankout", expected=2)
        assert any("nothing fabricated" in e for e in payload["errors"])
        assert not (work / "blankout" / "data.csv").exists()
        passed.append("blank image rejected: no data invented")

        # one series color absent: warning, no fabricated rows for it
        partial = blank()
        pts = [(px_of(x), py_linear(10 * x)) for x in range(11)]
        for p0, p1 in zip(pts, pts[1:]):
            draw_line(partial, p0, p1, RED, 1)
        partial_img = work / "partial.png"
        encode_png(partial_img, partial)
        out_partial = work / "partial"
        payload = run(partial_img, meta(), out_partial)
        assert payload["series"]["B"] == 0 and payload["warnings"]
        _, partial_rows = read_data(out_partial)
        assert all(name == "A" for name, _, _ in partial_rows)
        result = json.loads((out_partial / "result.json").read_text(encoding="utf-8"))
        assert result["series_summary"][1]["points"] == 0
        passed.append("invisible series reported as 0 points with warning, never fabricated")

        payload = run(chart, meta(y_axis={"type": "log", "min": 0, "max": 100}), work / "badlog", expected=2)
        assert any("min > 0" in e for e in payload["errors"])
        payload = run(chart, meta(y_axis={"type": "sqrt", "min": 0, "max": 100}), work / "badscale", expected=2)
        assert any("linear, log or fraction" in e for e in payload["errors"])
        bad_box = meta()
        bad_box["plot_box"] = {"x0": 0, "y0": 0, "x1": 9999, "y1": 9999}
        payload = run(chart, bad_box, work / "badbox", expected=2)
        assert any("plot_box" in e for e in payload["errors"])
        passed.append("illegal calibration (log min<=0, unknown axis type, out-of-image box) rejected")

        fake_jpg = work / "fake.jpg"
        fake_jpg.write_bytes(b"\xff\xd8\xff" + b"\x00" * 32)
        done = subprocess.run([sys.executable, str(SCRIPT), str(fake_jpg), str(out / "meta.json"), str(work / "jpg")],
                              text=True, capture_output=True)
        assert done.returncode == 2
        assert "Pillow" in done.stdout or "decode" in done.stdout
        passed.append("JPG without Pillow fails honestly (no silent fake decode)")

        first = hashlib.sha256((out / "data.csv").read_bytes()).hexdigest()
        run(chart, meta(), out)
        assert first == hashlib.sha256((out / "data.csv").read_bytes()).hexdigest()
        passed.append("repeat digitization byte-identical (deterministic)")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
