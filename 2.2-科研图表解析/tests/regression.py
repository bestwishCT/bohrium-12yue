#!/usr/bin/env python3
import copy
import hashlib
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/figread.py"


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"expected exit {expected}, got {completed.returncode}: {completed.stdout}\n{completed.stderr}")
    return json.loads(completed.stdout)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def base_calibration():
    return {
        "case_id": "synthetic-fig-001",
        "output_contract": {"required": ["case_id", "status", "claims", "table_readings", "figure_gaps", "series_gaps", "uncertainty"]},
        "figures": [{
            "figure_id": "F1", "image_file": "fig1.png", "subfigure": "a",
            "axes": {
                "x": {"type": "linear", "label": "Wavelength", "unit": "nm", "ticks": [{"pixel": 100, "value": 400}, {"pixel": 500, "value": 800}]},
                "y": {"type": "linear", "label": "Intensity", "unit": "a.u.", "ticks": [{"pixel": 400, "value": 0}, {"pixel": 100, "value": 100}]},
            },
            "legend_series": ["sample A", "sample B"],
        }],
        "gap_figures": [{"figure_id": "F2", "reason": "caption only in source; no pixels provided"}],
    }


def base_points():
    return {"points": [
        {"point_id": "p1", "figure_id": "F1", "series": "sample A", "x_pixel": 300, "y_pixel": 250, "read_basis": "marker", "y_error_pixels": [280, 220]},
        {"point_id": "p2", "figure_id": "F1", "series": "sample B", "x_pixel": 200, "y_pixel": 300, "read_basis": "marker"},
    ]}


def base_tables():
    return {"tables": [{"table_id": "T1", "source_locator": "synthetic paper Table 1", "columns": ["sample", "capacity (mg/g)"], "rows": [["sample A", "12.5"], ["sample B", "8.0"]]}]}


def base_result():
    return {
        "case_id": "synthetic-fig-001", "status": "partial",
        "claims": [
            {"claim_id": "C1", "statement": "Sample A reads 50 a.u. at 600 nm.", "evidence_kind": "direct_read", "evidence": [{"point_id": "p1"}]},
            {"claim_id": "C2", "statement": "Sample A intensity exceeds sample B at the read positions.", "evidence_kind": "inferred", "basis": "compare converted p1 and p2 y values", "evidence": [{"point_id": "p1"}, {"point_id": "p2"}]},
            {"claim_id": "C3", "statement": "F2 cannot be read.", "evidence_kind": "undetermined", "value": None},
        ],
        "table_readings": [{"table_id": "T1", "row": 0, "col": 1, "value": 12.5, "unit": "mg/g"}],
        "figure_gaps": [{"figure_id": "F2", "reason": "no pixels provided"}],
        "series_gaps": [],
        "uncertainty": ["pixel reading precision limits accuracy"],
    }


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        write(work / "cal.json", base_calibration())
        run(["calibrate", "--calibration", str(work / "cal.json"), "--out", str(work / "lock.json")])
        write(work / "points.json", base_points())
        converted = run(["convert", "--calibration", str(work / "lock.json"), "--points", str(work / "points.json"), "--out", str(work / "data.json")])
        data = json.loads((work / "data.json").read_text(encoding="utf-8"))
        p1, p2 = data["points"]
        assert p1["x"] == 600 and p1["y"] == 50 and p1["y_error"] == [40, 60], p1
        assert p2["x"] == 500 and abs(p2["y"] - 100 / 3) < 1e-8
        assert (work / "data.csv").is_file()
        assert converted["extrapolated_count"] == 0
        passed.append("linear calibration, y-down axis, error bar conversion exact")

        first_hash = hashlib.sha256((work / "data.json").read_bytes()).hexdigest()
        run(["convert", "--calibration", str(work / "lock.json"), "--points", str(work / "points.json"), "--out", str(work / "data.json")])
        assert first_hash == hashlib.sha256((work / "data.json").read_bytes()).hexdigest()
        passed.append("repeat conversion byte-identical")

        log_cal = base_calibration()
        log_cal["figures"][0]["axes"]["y"] = {"type": "log", "label": "Counts", "unit": "counts", "ticks": [{"pixel": 400, "value": 1}, {"pixel": 100, "value": 1000}]}
        write(work / "log-cal.json", log_cal)
        run(["calibrate", "--calibration", str(work / "log-cal.json"), "--out", str(work / "log-lock.json")])
        run(["convert", "--calibration", str(work / "log-lock.json"), "--points", str(work / "points.json"), "--out", str(work / "log-data.json")])
        log_data = json.loads((work / "log-data.json").read_text(encoding="utf-8"))
        assert abs(log_data["points"][0]["y"] - math.sqrt(1000)) < 1e-6
        passed.append("log axis conversion exact")

        write(work / "tables.json", base_tables())
        write(work / "result.json", base_result())

        def check(result=None, data_path=None, expected=0):
            write(work / "r.json", result if result is not None else base_result())
            return run(["check", "--calibration", str(work / "lock.json"), "--data", str(data_path or work / "data.json"), "--tables", str(work / "tables.json"), "--result", str(work / "r.json")], expected)

        assert check()["status"] == "checked"
        passed.append("valid claims, table readings and gap coverage accepted")

        bad = base_calibration()
        bad["figures"][0]["axes"]["x"]["ticks"][1]["pixel"] = 100
        write(work / "bad-cal.json", bad)
        rejected = run(["calibrate", "--calibration", str(work / "bad-cal.json"), "--out", str(work / "bad-lock.json")], 1)
        assert any("same pixel" in message for message in rejected["errors"])
        passed.append("degenerate calibration ticks rejected")

        bad = base_calibration()
        bad["figures"][0]["axes"]["y"] = {"type": "log", "unit": "counts", "ticks": [{"pixel": 400, "value": 0}, {"pixel": 100, "value": 100}]}
        write(work / "bad-cal.json", bad)
        rejected = run(["calibrate", "--calibration", str(work / "bad-cal.json"), "--out", str(work / "bad-lock.json")], 1)
        assert any("positive" in message for message in rejected["errors"])
        passed.append("log axis with non-positive tick rejected")

        bad = base_calibration()
        bad["figures"][0]["axes"]["x"]["ticks"] = [{"pixel": 100, "value": 400}, {"pixel": 300, "value": 900}, {"pixel": 500, "value": 800}]
        write(work / "bad-cal.json", bad)
        rejected = run(["calibrate", "--calibration", str(work / "bad-cal.json"), "--out", str(work / "bad-lock.json")], 1)
        assert any("monotonic" in message for message in rejected["errors"])
        passed.append("non-monotonic ticks rejected")

        bad = base_calibration()
        bad["figures"][0]["axes"]["x"]["ticks"] = [{"pixel": 100, "value": 400}, {"pixel": 300, "value": 700}, {"pixel": 500, "value": 800}]
        write(work / "bad-cal.json", bad)
        rejected = run(["calibrate", "--calibration", str(work / "bad-cal.json"), "--out", str(work / "bad-lock.json")], 1)
        assert any("collinear" in message for message in rejected["errors"])
        passed.append("non-collinear linear ticks rejected")

        bad_points = base_points()
        bad_points["points"][0]["series"] = "ghost series"
        write(work / "bad-points.json", bad_points)
        rejected = run(["convert", "--calibration", str(work / "lock.json"), "--points", str(work / "bad-points.json"), "--out", str(work / "bad-data.json")], 1)
        assert any("not in figure legend" in message for message in rejected["errors"])
        passed.append("series outside legend rejected")

        bad_points = base_points()
        bad_points["points"][0]["figure_id"] = "F2"
        write(work / "bad-points.json", bad_points)
        rejected = run(["convert", "--calibration", str(work / "lock.json"), "--points", str(work / "bad-points.json"), "--out", str(work / "bad-data.json")], 1)
        assert any("constructing data is forbidden" in message for message in rejected["errors"])
        passed.append("data construction on gap figure rejected")

        extra_points = base_points()
        extra_points["points"].append({"point_id": "p3", "figure_id": "F1", "series": "sample A", "x_pixel": 600, "y_pixel": 250, "read_basis": "curve"})
        write(work / "extra-points.json", extra_points)
        run(["convert", "--calibration", str(work / "lock.json"), "--points", str(work / "extra-points.json"), "--out", str(work / "extra-data.json")])
        extra = json.loads((work / "extra-data.json").read_text(encoding="utf-8"))
        assert extra["points"][2]["extrapolated"] is True
        passed.append("out-of-range point flagged extrapolated")

        bad = base_result()
        bad["table_readings"][0]["value"] = 99.9
        rejected = check(result=bad, expected=1)
        assert any("does not match verbatim cell" in message for message in rejected["errors"])
        passed.append("table reading contradicting cell rejected")

        bad = base_result()
        bad["table_readings"][0]["row"] = 9
        rejected = check(result=bad, expected=1)
        assert any("out of bounds" in message for message in rejected["errors"])
        passed.append("table row/col out of bounds rejected")

        bad = base_result()
        bad["claims"][0]["evidence"] = []
        rejected = check(result=bad, expected=1)
        assert any("direct_read requires" in message for message in rejected["errors"])
        passed.append("direct_read without evidence rejected")

        bad = base_result()
        bad["claims"][0]["evidence"] = [{"point_id": "fabricated"}]
        rejected = check(result=bad, expected=1)
        assert any("unknown point_id" in message for message in rejected["errors"])
        passed.append("fabricated point pointer rejected")

        empty_data = {"case_id": "synthetic-fig-001", "point_count": 0, "points": []}
        write(work / "empty-data.json", empty_data)
        bad = base_result()
        bad["claims"] = [bad["claims"][2]]
        rejected = check(result=bad, data_path=work / "empty-data.json", expected=1)
        assert any("no points and no declared series gap" in message for message in rejected["errors"])
        bad["series_gaps"] = [{"series": "sample A", "reason": "curve unreadable"}, {"series": "sample B", "reason": "curve unreadable"}]
        assert check(result=bad, data_path=work / "empty-data.json")["status"] in {"checked", "checked_with_warnings"}
        passed.append("missing series must be declared; honest empty readout accepted")

        bad = base_result()
        bad["figure_gaps"] = []
        rejected = check(result=bad, expected=1)
        assert any("must be preserved in result.figure_gaps" in message for message in rejected["errors"])
        passed.append("dropping declared gap figure rejected")

        bad = base_result()
        del bad["uncertainty"]
        rejected = check(result=bad, expected=1)
        assert any("output_contract field: uncertainty" in message for message in rejected["errors"])
        passed.append("missing contract field rejected")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
