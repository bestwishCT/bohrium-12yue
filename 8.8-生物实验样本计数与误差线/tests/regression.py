#!/usr/bin/env python3
"""Synthetic positive/negative regression for make_plot.py (stdlib only)."""
import hashlib
import json
import math
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/make_plot.py"
NS = "{http://www.w3.org/2000/svg}"

CONTROL = {"I1": 1.0, "I2": 2.0, "I3": 3.0, "I4": 4.0}
TREATED = {"I1": 2.0, "I2": 4.0, "I3": 6.0, "I4": 8.0}


def design(**overrides):
    base = {
        "case_id": "synthetic-bio-001",
        "group_column": "group", "individual_column": "individual",
        "replicate_column": "replicate", "value_column": "value",
        "groups": ["control", "treated"], "paired": True,
        "aggregation": "mean", "error_bar": "sd", "scale": "linear",
        "ylabel": "Fluorescence intensity (a.u.)", "figure_width_mm": 90,
    }
    base.update(overrides)
    return base


def write_csv(path, control=CONTROL, treated=TREATED, reps=3):
    lines = ["group,individual,replicate,value"]
    for group, table in (("control", control), ("treated", treated)):
        for ind, value in table.items():
            for rep in range(1, reps + 1):
                lines.append("%s,%s,%d,%s" % (group, ind, rep, "" if value is None else repr(value)))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(csv_path, dsn, out_dir, expected=0):
    out_dir.mkdir(parents=True, exist_ok=True)
    dsn_path = out_dir / "design.json"
    dsn_path.write_text(json.dumps(dsn, ensure_ascii=False), encoding="utf-8")
    done = subprocess.run([sys.executable, str(SCRIPT), str(csv_path), str(dsn_path), str(out_dir)],
                          text=True, capture_output=True)
    if done.returncode != expected:
        raise AssertionError("expected exit %d got %d: %s%s" % (expected, done.returncode, done.stdout, done.stderr))
    return json.loads(done.stdout)


def result_of(out_dir):
    return json.loads((out_dir / "result.json").read_text(encoding="utf-8"))


def svg_items(out_dir, role):
    tree = ET.parse(out_dir / "figure.svg")
    return [node for node in tree.iter() if node.get("data-role") == role]


def close(a, b, tol=1e-4):
    assert a is not None and b is not None and abs(a - b) <= tol, (a, b)


def png_info(path):
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    ppm = None
    offset = 8
    while offset < len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        tag = data[offset + 4:offset + 8]
        if tag == b"pHYs":
            ppm = struct.unpack(">II", data[offset + 8:offset + 16])[0]
        offset += 12 + length
    return width, height, ppm


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="reg-", dir=ROOT) as tmp:
        work = Path(tmp)
        raw = work / "raw.csv"
        write_csv(raw)

        out = work / "linear"
        run(raw, design(), out)
        res = result_of(out)
        assert res["groups"]["control"]["n"] == 4 and res["groups"]["treated"]["n"] == 4
        close(res["groups"]["control"]["center_display"], 2.5)
        close(res["groups"]["treated"]["center_display"], 5.0)
        sd_control = math.sqrt(5.0 / 3.0)
        close(res["groups"]["control"]["error_working"], sd_control)
        close(res["groups"]["control"]["error_lo_display"], 2.5 - sd_control)
        close(res["groups"]["control"]["error_hi_display"], 2.5 + sd_control)
        assert res["technical_measurement_rows"] == 24
        caption = (out / "caption.txt").read_text(encoding="utf-8")
        assert "control n = 4" in caption and "treated n = 4" in caption
        assert "arithmetic means" in caption and "SD" in caption and "ddof=1" in caption
        assert "paired design" in caption
        passed.append("linear SD: centers, sample SD (ddof=1), n and caption exact")

        points = svg_items(out, "point")
        assert len(points) == 8
        for group, table in (("control", CONTROL), ("treated", TREATED)):
            got = {p.get("data-individual"): float(p.get("data-value")) for p in points if p.get("data-group") == group}
            assert got == table, got
        means = {m.get("data-group"): float(m.get("data-value")) for m in svg_items(out, "mean")}
        close(means["control"], 2.5)
        close(means["treated"], 5.0)
        bars = {b.get("data-group"): (float(b.get("data-lo")), float(b.get("data-hi"))) for b in svg_items(out, "errorbar")}
        close(bars["control"][0], 2.5 - sd_control)
        close(bars["control"][1], 2.5 + sd_control)
        assert len(svg_items(out, "pair")) == 4
        passed.append("SVG points/means/error bars/pair lines agree with data (n=4 pairs, not 24 rows)")

        out_sem = work / "sem"
        run(raw, design(error_bar="sem"), out_sem)
        sem = result_of(out_sem)["groups"]["control"]["error_working"]
        close(sem, sd_control / 2.0)
        assert "SEM = SD/sqrt(n)" in (out_sem / "caption.txt").read_text(encoding="utf-8")
        passed.append("SEM error bars computed as SD/sqrt(n) per design")

        log_raw = work / "log.csv"
        write_csv(log_raw, control={"I1": 1.0, "I2": 10.0, "I3": 100.0, "I4": 1000.0},
                  treated={"I1": 10.0, "I2": 100.0, "I3": 1000.0, "I4": 10000.0})
        out_log = work / "log"
        run(log_raw, design(scale="log10"), out_log)
        logres = result_of(out_log)
        close(logres["groups"]["control"]["center_display"], 10.0 ** 1.5)
        close(logres["groups"]["control"]["error_working"], sd_control)
        close(logres["groups"]["control"]["error_lo_display"], 10.0 ** (1.5 - sd_control))
        close(logres["groups"]["control"]["error_hi_display"], 10.0 ** (1.5 + sd_control))
        logcap = (out_log / "caption.txt").read_text(encoding="utf-8")
        assert "geometric means" in logcap and "log10" in logcap and "back-transformed" in logcap
        passed.append("log10: geometric mean center, statistics in log space, asymmetric back-transformed bars")

        agg_raw = work / "agg.csv"
        agg_raw.write_text("group,individual,replicate,value\ncontrol,I1,1,10\ncontrol,I1,2,1000\n"
                           "treated,I1,1,10\ntreated,I1,2,1000\n", encoding="utf-8")
        out_agg = work / "agg"
        run(agg_raw, design(scale="log10"), out_agg)
        agg = result_of(out_agg)
        close(agg["groups"]["control"]["values_display"][0], 100.0)  # geometric, not (10+1000)/2=505
        assert agg["groups"]["control"]["error_working"] is None  # n=1: no invented error bar
        passed.append("log-scale technical aggregation is geometric (10,1000 -> 100); n=1 has no error bar")

        pair_raw = work / "pair.csv"
        control5 = dict(CONTROL, I5=7.0)
        write_csv(pair_raw, control=control5)
        out_pair = work / "pair"
        run(pair_raw, design(), out_pair)
        paired = result_of(out_pair)
        assert paired["excluded_individuals"] == ["I5"]
        assert paired["groups"]["control"]["n"] == 4 and paired["groups"]["treated"]["n"] == 4
        assert "1 excluded" in (out_pair / "caption.txt").read_text(encoding="utf-8")
        assert all(p.get("data-individual") != "I5" for p in svg_items(out_pair, "point"))
        passed.append("paired design drops incomplete individual entirely; no fabricated partner value")

        unpaired_missing = work / "missing.csv"
        write_csv(unpaired_missing, treated={"I1": 2.0, "I2": 4.0, "I3": 6.0, "I4": None})
        out_miss = work / "missing"
        run(unpaired_missing, design(paired=False), out_miss)
        missed = result_of(out_miss)
        assert missed["groups"]["treated"]["n"] == 3
        assert missed["warnings"] and "not imputed" in " ".join(missed["warnings"])
        assert "treated n = 3" in (out_miss / "caption.txt").read_text(encoding="utf-8")
        passed.append("missing measurements skipped with warning, never imputed; n and caption follow")

        empty = work / "empty.csv"
        empty.write_text("group,individual,replicate,value\n", encoding="utf-8")
        payload = run(empty, design(), work / "empty", expected=2)
        assert any("no data rows" in e for e in payload["errors"])
        passed.append("empty raw.csv rejected honestly")

        zero = work / "zero.csv"
        write_csv(zero, control=dict(CONTROL, I1=0.0))
        payload = run(zero, design(scale="log10"), work / "zero", expected=2)
        assert any("log10" in e and "> 0" in e for e in payload["errors"])
        passed.append("log10 with non-positive value rejected (no clamping/fabrication)")

        payload = run(raw, design(error_bar="ci95"), work / "badbar", expected=2)
        assert any("error_bar" in e for e in payload["errors"])
        passed.append("unsupported error-bar rule rejected instead of guessed")

        width, height, ppm = png_info(out / "figure.png")
        assert width == round(90 * 600 / 25.4) and ppm == round(600 / 0.0254)
        passed.append("figure.png is a real 600 dpi PNG (IHDR size + pHYs verified)")

        first = hashlib.sha256((out / "figure.svg").read_bytes()).hexdigest()
        run(raw, design(), out)
        assert first == hashlib.sha256((out / "figure.svg").read_bytes()).hexdigest()
        passed.append("repeat run byte-identical (deterministic jitter)")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
