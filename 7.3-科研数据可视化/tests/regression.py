#!/usr/bin/env python3
"""Synthetic regression for the SVG figure skill (no formal case answers)."""
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/figures.py"


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"expected exit {expected}, got {completed.returncode}: {completed.stdout}\n{completed.stderr}")
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError:
        raise AssertionError(completed.stdout + completed.stderr)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_csv(path, header, rows):
    lines = [",".join(header)] + [",".join(str(cell) for cell in row) for row in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def mean(values):
    return sum(values) / len(values)


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        data_rows = [("A", 10.0), ("A", 12.0), ("A", 11.0),
                     ("B", 15.0), ("B", 17.0), ("B", 16.0),
                     ("C", 9.0), ("C", 8.0), ("C", 10.0), ("C", "NA")]
        write_csv(work / "data.csv", ["group", "y"], data_rows)
        spec = {"chart": "bar", "x": "group", "y": "y", "aggregate": "mean", "error": "sd",
                "unit": "MPa", "title": "Synthetic demo", "yscale": "linear"}
        write_json(work / "spec.json", spec)

        many = [(f"cat{i:02d}", float(i)) for i in range(12)]
        write_csv(work / "many.csv", ["group", "y"], many)
        write_json(work / "plan-params.json", {"x": "group", "y": "y", "purpose": "comparison"})
        run(["plan", "--data", str(work / "many.csv"), "--params", str(work / "plan-params.json"),
             "--out", str(work / "plan.json")])
        plan = json.loads((work / "plan.json").read_text(encoding="utf-8"))
        assert any(r["chart"] == "bar" for r in plan["recommended"])
        assert any(r["chart"] == "pie" for r in plan["not_recommended"])
        assert any(r["chart"] == "truncated-bar" for r in plan["not_recommended"])
        passed.append("plan recommends zero-baseline bars and rejects pie/truncated bars for 12-category comparison")

        run(["plot", "--data", str(work / "data.csv"), "--spec", str(work / "spec.json"),
             "--out", str(work / "fig.svg")])
        sidecar = json.loads((work / "fig.data.json").read_text(encoding="utf-8"))
        expected_means = {"A": mean([10.0, 12.0, 11.0]), "B": mean([15.0, 17.0, 16.0]), "C": mean([9.0, 8.0, 10.0])}
        assert sidecar["excluded_rows"] == 1 and sidecar["n_rows"] == 10
        for element in sidecar["elements"]:
            assert abs(element["value"] - expected_means[element["category"]]) < 1e-9
            assert element["n"] == 3
        svg = (work / "fig.svg").read_text(encoding="utf-8")
        assert "MPa" in svg and "+/-1 SD" in svg and "N=10 rows, 1 excluded" in svg
        assert sidecar["axis"]["y_min"] == 0.0
        run(["check", "--data", str(work / "data.csv"), "--spec", str(work / "spec.json"),
             "--svg", str(work / "fig.svg"), "--sidecar", str(work / "fig.data.json")])
        passed.append("bar values equal independently computed group means; units/error definition/caption present; check passes")

        tampered_svg = re.sub(r'(<rect id="bar-0"[^>]*height=")([0-9.]+)(")',
                              lambda m: m.group(1) + str(float(m.group(2)) * 1.5) + m.group(3), svg)
        (work / "tampered.svg").write_text(tampered_svg, encoding="utf-8")
        rejected = run(["check", "--data", str(work / "data.csv"), "--spec", str(work / "spec.json"),
                        "--svg", str(work / "tampered.svg"), "--sidecar", str(work / "fig.data.json")], 1)
        assert any("height" in message for message in rejected["errors"]), rejected
        passed.append("inflated bar height in SVG rejected (figure geometry must match data)")

        bad_sidecar = json.loads((work / "fig.data.json").read_text(encoding="utf-8"))
        bad_sidecar["elements"][1]["value"] = 99.0
        write_json(work / "bad.data.json", bad_sidecar)
        rejected = run(["check", "--data", str(work / "data.csv"), "--spec", str(work / "spec.json"),
                        "--svg", str(work / "fig.svg"), "--sidecar", str(work / "bad.data.json")], 1)
        assert any("value" in message for message in rejected["errors"]), rejected
        passed.append("tampered sidecar value rejected against raw data")

        dropped = json.loads((work / "fig.data.json").read_text(encoding="utf-8"))
        dropped["elements"] = dropped["elements"][:-1]
        write_json(work / "dropped.data.json", dropped)
        rejected = run(["check", "--data", str(work / "data.csv"), "--spec", str(work / "spec.json"),
                        "--svg", str(work / "fig.svg"), "--sidecar", str(work / "dropped.data.json")], 1)
        assert any("list length differs" in message for message in rejected["errors"]), rejected
        passed.append("dropped category in sidecar rejected (full coverage required)")

        no_unit_svg = svg.replace("y (MPa)", "y")
        (work / "no-unit.svg").write_text(no_unit_svg, encoding="utf-8")
        rejected = run(["check", "--data", str(work / "data.csv"), "--spec", str(work / "spec.json"),
                        "--svg", str(work / "no-unit.svg"), "--sidecar", str(work / "fig.data.json")], 1)
        assert any("labels/units/caption" in message for message in rejected["errors"]), rejected
        passed.append("removing the unit from the axis label rejected")

        no_err_svg = svg.replace("Error bars: +/-1 SD (sample standard deviation)", "")
        (work / "no-err.svg").write_text(no_err_svg, encoding="utf-8")
        rejected = run(["check", "--data", str(work / "data.csv"), "--spec", str(work / "spec.json"),
                        "--svg", str(work / "no-err.svg"), "--sidecar", str(work / "fig.data.json")], 1)
        assert any("labels/units/caption" in message for message in rejected["errors"]), rejected
        passed.append("error bars without their definition text rejected")

        truncated = dict(spec, y_min=5)
        write_json(work / "truncated.json", truncated)
        rejected = run(["plot", "--data", str(work / "data.csv"), "--spec", str(work / "truncated.json"),
                        "--out", str(work / "trunc.svg")], 1)
        assert any("zero baseline" in message for message in rejected["errors"]), rejected
        passed.append("truncated bar baseline refused at plot time")

        no_unit_spec = {k: v for k, v in spec.items() if k != "unit"}
        write_json(work / "no-unit-spec.json", no_unit_spec)
        rejected = run(["plot", "--data", str(work / "data.csv"), "--spec", str(work / "no-unit-spec.json"),
                        "--out", str(work / "nu.svg")], 1)
        assert any("unit" in message for message in rejected["errors"]), rejected
        bad_error = dict(spec, error="vibes")
        write_json(work / "bad-error.json", bad_error)
        rejected = run(["plot", "--data", str(work / "data.csv"), "--spec", str(work / "bad-error.json"),
                        "--out", str(work / "be.svg")], 1)
        assert any("error must be one of" in message for message in rejected["errors"]), rejected
        passed.append("missing unit and undefined error-bar type refused at plot time")

        log_spec = dict(spec, yscale="log")
        write_json(work / "log.json", log_spec)
        write_csv(work / "zero.csv", ["group", "y"], [("A", 0.0), ("A", 5.0), ("B", 3.0)])
        rejected = run(["plot", "--data", str(work / "zero.csv"), "--spec", str(work / "log.json"),
                        "--out", str(work / "log.svg")], 1)
        assert any("log axis" in message for message in rejected["errors"]), rejected
        passed.append("log axis with non-positive values refused")

        write_csv(work / "empty.csv", ["group", "y"], [])
        rejected = run(["plot", "--data", str(work / "empty.csv"), "--spec", str(work / "spec.json"),
                        "--out", str(work / "empty.svg")], 1)
        assert any("empty data" in message for message in rejected["errors"]), rejected
        passed.append("empty data refused honestly instead of drawing an empty figure")

        scatter_rows = [(i, round(0.5 * i + 1, 4), round(2.0 * i - 3, 4)) for i in range(12)]
        scatter_rows.append((99, "NA", 5.0))
        write_csv(work / "scatter.csv", ["id", "x", "y"], scatter_rows)
        scatter_spec = {"chart": "scatter", "x": "x", "y": "y", "unit": "mm"}
        write_json(work / "scatter-spec.json", scatter_spec)
        run(["plot", "--data", str(work / "scatter.csv"), "--spec", str(work / "scatter-spec.json"),
             "--out", str(work / "scatter.svg")])
        scatter_side = json.loads((work / "scatter.data.json").read_text(encoding="utf-8"))
        assert len(scatter_side["elements"]) == 12 and scatter_side["excluded_rows"] == 1
        assert {e["row_index"] for e in scatter_side["elements"]} == set(range(12))
        run(["check", "--data", str(work / "scatter.csv"), "--spec", str(work / "scatter-spec.json"),
             "--svg", str(work / "scatter.svg"), "--sidecar", str(work / "scatter.data.json")])
        scatter_svg = (work / "scatter.svg").read_text(encoding="utf-8")
        moved = re.sub(r'(<circle id="pt-3"[^>]*cy=")([0-9.]+)(")',
                       lambda m: m.group(1) + str(float(m.group(2)) + 20) + m.group(3), scatter_svg)
        (work / "moved.svg").write_text(moved, encoding="utf-8")
        rejected = run(["check", "--data", str(work / "scatter.csv"), "--spec", str(work / "scatter-spec.json"),
                        "--svg", str(work / "moved.svg"), "--sidecar", str(work / "scatter.data.json")], 1)
        assert any("cy" in message for message in rejected["errors"]), rejected
        passed.append("scatter plots every valid row; moved point rejected by coordinate recomputation")

        write_json(work / "trend-params.json", {"x": "group", "y": "y", "purpose": "trend"})
        run(["plan", "--data", str(work / "data.csv"), "--params", str(work / "trend-params.json"),
             "--out", str(work / "trend-plan.json")])
        trend_plan = json.loads((work / "trend-plan.json").read_text(encoding="utf-8"))
        assert any(r["chart"] == "line" and "not ordered" in r["reason"] for r in trend_plan["not_recommended"])
        line_rows = [(f"2024-01-{d:02d}", float(d)) for d in range(1, 8)]
        write_csv(work / "series.csv", ["date", "y"], line_rows)
        line_spec = {"chart": "line", "x": "date", "y": "y", "unit": "MPa"}
        write_json(work / "line-spec.json", line_spec)
        run(["plot", "--data", str(work / "series.csv"), "--spec", str(work / "line-spec.json"),
             "--out", str(work / "line.svg")])
        run(["check", "--data", str(work / "series.csv"), "--spec", str(work / "line-spec.json"),
             "--svg", str(work / "line.svg"), "--sidecar", str(work / "line.data.json")])
        passed.append("trend plan rejects lines on unordered categories; date-ordered line renders and passes check")

        digest = hashlib.sha256((work / "fig.svg").read_bytes()).hexdigest()
        run(["plot", "--data", str(work / "data.csv"), "--spec", str(work / "spec.json"),
             "--out", str(work / "fig.svg")])
        assert hashlib.sha256((work / "fig.svg").read_bytes()).hexdigest() == digest
        passed.append("repeat rendering is byte-identical (deterministic)")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
