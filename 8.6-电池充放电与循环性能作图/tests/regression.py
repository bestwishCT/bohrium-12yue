#!/usr/bin/env python3
"""Synthetic positive/negative regression for plot_cycles.py (stdlib only)."""
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/plot_cycles.py"
NS = "{http://www.w3.org/2000/svg}"

CHARGE = [0.50, 0.49, 0.48, 0.47, 0.46]
DISCHARGE = [0.48, 0.47, 0.46, 0.45, 0.44]


def base_config(**overrides):
    cfg = {
        "case_id": "synthetic-battery-001",
        "active_mass": {"value": 2.0, "unit": "mg"},
        "capacity_unit": "mAh",
        "capacity_type": "discharge",
        "retention_baseline_cycle": 1,
        "coulombic_efficiency": "discharge_over_charge",
        "figure_width_mm": 160,
    }
    cfg.update(overrides)
    return cfg


def write_wide(path, charge=CHARGE, discharge=DISCHARGE, cycles=(1, 2, 3, 4, 5), factor=1.0):
    lines = ["cycle,charge_capacity,discharge_capacity"]
    for c, ch, dis in zip(cycles, charge, discharge):
        lines.append("%d,%s,%s" % (c, "" if ch is None else repr(ch * factor),
                                   "" if dis is None else repr(dis * factor)))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_long(path):
    lines = ["循环,工步,容量"]
    for i, (ch, dis) in enumerate(zip(CHARGE, DISCHARGE), start=1):
        lines.append("%d,充电,%r" % (i, ch))
        lines.append("%d,放电,%r" % (i, dis))
        lines.append("%d,静置," % i)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(csv_path, cfg, out_dir, expected=0):
    cfg_path = out_dir / "config.json"
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    done = subprocess.run([sys.executable, str(SCRIPT), str(csv_path), str(cfg_path), str(out_dir)],
                          text=True, capture_output=True)
    if done.returncode != expected:
        raise AssertionError("expected exit %d got %d: %s%s" % (expected, done.returncode, done.stdout, done.stderr))
    payload = json.loads(done.stdout)
    return payload


def load_result(out_dir):
    return json.loads((out_dir / "result.json").read_text(encoding="utf-8"))


def svg_polylines(out_dir, series):
    tree = ET.parse(out_dir / "figure.svg")
    runs = []
    for node in tree.iter(NS + "polyline"):
        if node.get("data-series") == series:
            runs.append([tuple(map(float, p.split(","))) for p in node.get("points").split()])
    return runs


def close(a, b, tol=1e-4):
    assert a is not None and b is not None and abs(a - b) <= tol, (a, b)


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="reg-", dir=ROOT) as tmp:
        work = Path(tmp)
        wide = work / "wide.csv"
        write_wide(wide)

        out = work / "pos"
        run(wide, base_config(), out)
        result = load_result(out)
        assert result["status"] == "complete" and result["case_id"] == "synthetic-battery-001"
        assert result["metrics"]["cycles"] == [1, 2, 3, 4, 5]
        for got, cap in zip(result["metrics"]["discharge_specific"], DISCHARGE):
            close(got, cap / 0.002)  # 0.48 mAh / 0.002 g = 240 mAh/g
        close(result["metrics"]["discharge_specific"][0], 240.0)
        for got, dis in zip(result["metrics"]["retention"], DISCHARGE):
            close(got, dis / DISCHARGE[0] * 100.0)
        for got, ch, dis in zip(result["metrics"]["ce"], CHARGE, DISCHARGE):
            close(got, dis / ch * 100.0)
        assert result["missing_cycles"] == [] and result["missing_ce_cycles"] == []
        passed.append("wide-format metrics: specific capacity, retention, CE exact per config")

        # SVG annotations must agree with the computed data.
        svg_text = (out / "figure.svg").read_text(encoding="utf-8")
        retention_match = re.search(r'Retention@cycle(\d+) = ([\d.]+)%', svg_text)
        ce_match = re.search(r'Mean CE = ([\d.]+)% .*n=(\d+)', svg_text)
        assert retention_match and ce_match, svg_text
        assert int(retention_match.group(1)) == result["annotations"]["retention_cycle"] == 5
        close(float(retention_match.group(2)), result["metrics"]["retention"][-1], 0.05)
        mean_ce = sum(result["metrics"]["ce"]) / 5
        close(float(ce_match.group(1)), mean_ce, 0.05)
        assert int(ce_match.group(2)) == 5
        assert len(svg_polylines(out, "discharge_specific")[0]) == 5
        passed.append("SVG annotations and polyline point counts consistent with data")

        long_csv = work / "long.csv"
        write_long(long_csv)
        out_long = work / "long"
        run(long_csv, base_config(), out_long)
        assert load_result(out_long)["metrics"] == result["metrics"]
        passed.append("long format with Chinese headers and rest steps equals wide format")

        ah_csv = work / "ah.csv"
        write_wide(ah_csv, factor=1e-3)
        out_ah = work / "ah"
        run(ah_csv, base_config(capacity_unit="Ah", active_mass={"value": 0.002, "unit": "g"}), out_ah)
        assert load_result(out_ah)["metrics"] == result["metrics"]
        out_ug = work / "ug"
        run(wide, base_config(active_mass={"value": 2000.0, "unit": "ug"}), out_ug)
        assert load_result(out_ug)["metrics"] == result["metrics"]
        passed.append("Ah->mAh and g/mg/ug mass conversions give identical specific capacities")

        out_alt = work / "alt"
        run(wide, base_config(capacity_type="charge", retention_baseline_cycle=2,
                              coulombic_efficiency="charge_over_discharge"), out_alt)
        alt = load_result(out_alt)
        close(alt["metrics"]["retention"][0], CHARGE[0] / CHARGE[1] * 100.0)
        close(alt["metrics"]["ce"][0], CHARGE[0] / DISCHARGE[0] * 100.0)
        assert "baseline cycle 2" in (out_alt / "figure.svg").read_text(encoding="utf-8")
        passed.append("config-driven baseline cycle, capacity type and inverted CE definition honored")

        gap_csv = work / "gap.csv"
        write_wide(gap_csv, charge=[CHARGE[i] for i in (0, 1, 3, 4)],
                   discharge=[DISCHARGE[i] for i in (0, 1, 3, 4)], cycles=(1, 2, 4, 5))
        out_gap = work / "gap"
        run(gap_csv, base_config(), out_gap)
        gap = load_result(out_gap)
        assert gap["missing_cycles"] == [3]
        assert gap["metrics"]["cycles"] == [1, 2, 3, 4, 5]
        assert gap["metrics"]["discharge_specific"][2] is None
        assert gap["metrics"]["retention"][2] is None and gap["metrics"]["ce"][2] is None
        runs = svg_polylines(out_gap, "discharge_specific")
        assert len(runs) == 2 and [len(r) for r in runs] == [2, 2], runs
        passed.append("missing cycle stays a gap: no fabricated value, polyline split, listed in result")

        blank_pair = work / "blank.csv"
        write_wide(blank_pair, discharge=[DISCHARGE[0], DISCHARGE[1], DISCHARGE[2], None, DISCHARGE[4]])
        out_blank = work / "blank"
        run(blank_pair, base_config(), out_blank)
        blank = load_result(out_blank)
        assert blank["metrics"]["ce"][3] is None and 4 in blank["missing_ce_cycles"]
        assert blank["annotations"]["ce_n"] == 4
        assert "n=4" in (out_blank / "figure.svg").read_text(encoding="utf-8")
        passed.append("missing discharge cell yields missing CE, never an invented efficiency")

        no_base = work / "nobase.csv"
        write_wide(no_base, charge=CHARGE[1:], discharge=DISCHARGE[1:], cycles=(2, 3, 4, 5))
        payload = run(no_base, base_config(), work / "nobase", expected=2)
        assert any("baseline" in e for e in payload["errors"])
        assert not (work / "nobase" / "result.json").exists()
        passed.append("missing baseline cycle rejected instead of silently substituting")

        empty = work / "empty.csv"
        empty.write_text("cycle,charge_capacity,discharge_capacity\n", encoding="utf-8")
        payload = run(empty, base_config(), work / "empty", expected=2)
        assert any("no usable" in e for e in payload["errors"])
        truly_empty = work / "zero.csv"
        truly_empty.write_text("", encoding="utf-8")
        run(truly_empty, base_config(), work / "zero", expected=2)
        passed.append("empty CSV and header-only CSV rejected honestly")

        payload = run(wide, base_config(active_mass={"value": 2.0, "unit": "oz"}), work / "badunit", expected=2)
        assert any("active_mass.unit" in e for e in payload["errors"])
        payload = run(wide, base_config(capacity_unit="Wh"), work / "badcap", expected=2)
        assert any("capacity_unit" in e for e in payload["errors"])
        payload = run(wide, base_config(coulombic_efficiency="whatever"), work / "badce", expected=2)
        assert any("coulombic_efficiency" in e for e in payload["errors"])
        passed.append("unknown units and illegal CE definition rejected (no guess conversion)")

        out_range = work / "range"
        run(wide, base_config(cycle_range=[2, 4], retention_baseline_cycle=2), out_range)
        ranged = load_result(out_range)
        assert ranged["metrics"]["cycles"] == [2, 3, 4]
        close(ranged["metrics"]["retention"][0], 100.0)
        passed.append("cycle_range filter with in-range baseline")

        first = hashlib.sha256((out / "figure.svg").read_bytes()).hexdigest()
        run(wide, base_config(), out)
        assert first == hashlib.sha256((out / "figure.svg").read_bytes()).hexdigest()
        passed.append("repeat run byte-identical (deterministic)")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
