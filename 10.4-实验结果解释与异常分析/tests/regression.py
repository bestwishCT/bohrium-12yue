#!/usr/bin/env python3
"""Synthetic regression suite for the result-interpretation/anomaly skill.

All fixtures below are synthetic illustrations, not official case answers.
Run: python3 tests/regression.py  (exit 0 when every group passes)
"""
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/interpret.py"


def load_module():
    spec = importlib.util.spec_from_file_location("interpret", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"expected exit {expected}, got {completed.returncode}: {completed.stdout}\n{completed.stderr}")
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError:
        raise AssertionError(completed.stdout + completed.stderr)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def schema():
    return {
        "type": "object", "additionalProperties": False,
        "required": ["case_id", "status", "interpretation", "flagged_total", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "interpretation": {"type": "object"},
            "flagged_total": {"type": "integer"},
            "uncertainty": {"type": "array"},
        },
    }


def base_case():
    s1_values = [0.10, 0.12, 0.14, 0.16, 0.18, 0.20, 0.22, 2.90, 0.26, 3.00]
    s1_points = [{"point_id": f"p{i + 1}", "x": i, "value": value, "batch": "B1",
                  "replicate_group": "g1" if i < 5 else "g2"} for i, value in enumerate(s1_values)]
    return {
        "case_id": "synthetic-results-001",
        "series": [
            {"series_id": "s1", "metric": "absorbance", "unit": "OD", "x_key": "time_h", "points": s1_points},
            {"series_id": "s2", "metric": "signal", "unit": "mV", "x_key": "time_h",
             "points": [{"point_id": "r1", "x": 0, "value": 1.0, "replicate_group": "g3"},
                        {"point_id": "r2", "x": 1, "value": 1.1, "replicate_group": "g3"}]},
        ],
        "instrument": {"range": [0.0, 3.0]},
        "thresholds": {"robust_z": 3.5},
        "logs": [{"log_id": "L1", "text": "Device log: detector saturated at 3.0 OD on channel 2 during run 8."}],
        "output_contract": schema(),
    }


def build_interpretation(module, case):
    stats, errors = module.compute_stats(case)
    assert not errors, errors
    by_series = {s["series_id"]: s for s in stats["series"]}
    trends = []
    for series in stats["series"]:
        trends.append({"series_id": series["series_id"], "direction": series["direction"], "slope": series["slope"],
                       "statement": f"{series['series_id']} trends {series['direction']} over the measured window",
                       "basis_points": [series["point_ids"][0], series["point_ids"][-1]]})
    anomalies = []
    for series in stats["series"]:
        z_by_point = {p["point_id"]: p["z"] for p in series["points"]}
        for point_id in sorted(set(series["flagged_outliers"]) | set(series["saturated"])):
            explained = point_id == "p8"
            anomalies.append({"point_id": point_id, "series_id": series["series_id"],
                              "deviation": round(abs(z_by_point[point_id]), 6), "method": series["method"],
                              "threshold": stats["threshold"], "comparison_basis": "series median/MAD",
                              "explanation_status": "explained" if explained else "unexplained",
                              "cause_refs": ["C1"] if explained else []})
    return {
        "trends": trends,
        "anomalies": anomalies,
        "causes": [{"cause_id": "C1", "rank": 1, "hypothesis": "detector contamination spike at p8",
                    "supporting_evidence": [{"quote": "detector saturated at 3.0 OD", "locator": "logs L1"}],
                    "excluding_evidence": [], "correlation_causation_risk": "co-occurrence is not proof of cause",
                    "testable_check": "rerun p8 with a cleaned detector"}],
        "recheck_steps": [{"step_id": "RC1", "action": "re-read the raw value field", "target": "series s1 point p8 value",
                           "purpose": "confirm the outlier is not a transcription error"}],
        "followups": [{"experiment_id": "F1", "change": "add a replicate and dilute the sample for p10",
                       "addresses": ["p10"], "expected_discrimination": "saturation should disappear on dilution"}],
        "unexplained": ["p10 saturation not yet explained"],
        "data_issues": [{"series_id": "s2", "issue": "insufficient_replicates", "object_id": "g3", "detail": "only 2 replicates"}],
        "uncertainty": ["two-point series s2 cannot establish variance"],
    }


def final_result(interpretation, audit):
    return {"case_id": audit["case_id"], "status": "complete", "interpretation": copy.deepcopy(interpretation),
            "flagged_total": audit["computed"]["flagged_total"], "uncertainty": ["synthetic illustration"]}


def main():
    module = load_module()
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        case = base_case()
        case_path = work / "case.json"
        write(case_path, case)
        stats_path = work / "stats.json"
        computed = run(["stats", "--case", str(case_path), "--out", str(stats_path)])
        assert computed["flagged_outliers"]["s1"] == ["p8", "p10"], computed
        assert computed["saturated"]["s1"] == ["p10"]
        assert computed["directions"] == {"s1": "increasing", "s2": "increasing"}
        assert computed["data_issues"] == [{"series_id": "s2", "issue": "insufficient_replicates", "object_id": "g3"}]
        passed.append("stats recompute robust-z anomalies, saturation and data issues")

        interpretation = build_interpretation(module, case)
        interp_path = work / "interpretation.json"
        write(interp_path, interpretation)
        audit_path = work / "audit.json"
        validated = run(["validate", "--case", str(case_path), "--interpretation", str(interp_path), "--out", str(audit_path)])
        assert validated["status"] == "ok", validated
        passed.append("valid five-section interpretation passes revalidation")

        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        result_path = work / "result.json"
        write(result_path, final_result(interpretation, audit))
        checked = run(["check", "--case", str(case_path), "--audit", str(audit_path), "--result", str(result_path)])
        assert checked["status"] == "checked", checked
        passed.append("valid delivery passes schema and revalidation gate")

        empty_case = base_case()
        empty_case["series"] = []
        write(work / "empty-case.json", empty_case)
        rejected = run(["stats", "--case", str(work / "empty-case.json"), "--out", str(work / "empty-stats.json")], 1)
        assert any("no measurement series" in message for message in rejected["errors"])
        passed.append("empty measurement input rejected honestly")

        wrong_direction = copy.deepcopy(interpretation)
        wrong_direction["trends"][0]["direction"] = "decreasing"
        write(work / "wrong-direction.json", wrong_direction)
        rejected = run(["validate", "--case", str(case_path), "--interpretation", str(work / "wrong-direction.json"), "--out", str(work / "a.json")], 1)
        assert any("!= recomputed 'increasing'" in message for message in rejected["errors"])
        wrong_slope = copy.deepcopy(interpretation)
        wrong_slope["trends"][0]["slope"] = 0.999
        write(work / "wrong-slope.json", wrong_slope)
        rejected = run(["validate", "--case", str(case_path), "--interpretation", str(work / "wrong-slope.json"), "--out", str(work / "a.json")], 1)
        assert any("slope" in message and "!= recomputed" in message for message in rejected["errors"])
        passed.append("trend direction and slope must match the readings")

        missing_trend = copy.deepcopy(interpretation)
        missing_trend["trends"] = [missing_trend["trends"][0]]
        write(work / "missing-trend.json", missing_trend)
        rejected = run(["validate", "--case", str(case_path), "--interpretation", str(work / "missing-trend.json"), "--out", str(work / "a.json")], 1)
        assert any("series s2 has no trend" in message for message in rejected["errors"])
        passed.append("every series must be interpreted")

        normal_as_anomaly = copy.deepcopy(interpretation)
        normal_as_anomaly["anomalies"].append({"point_id": "p1", "series_id": "s1", "deviation": 0.5, "method": "robust_z",
                                               "threshold": 3.5, "comparison_basis": "series median/MAD",
                                               "explanation_status": "explained", "cause_refs": ["C1"]})
        write(work / "normal-as-anomaly.json", normal_as_anomaly)
        rejected = run(["validate", "--case", str(case_path), "--interpretation", str(work / "normal-as-anomaly.json"), "--out", str(work / "a.json")], 1)
        assert any("not anomalous under the declared threshold" in message for message in rejected["errors"])
        passed.append("normal variation cannot be labeled anomaly")

        silent = copy.deepcopy(interpretation)
        silent["anomalies"] = [a for a in silent["anomalies"] if a["point_id"] != "p10"]
        silent["unexplained"] = []
        write(work / "silent.json", silent)
        rejected = run(["validate", "--case", str(case_path), "--interpretation", str(work / "silent.json"), "--out", str(work / "a.json")], 1)
        assert any("silently ignored" in message for message in rejected["errors"])
        passed.append("flagged anomaly cannot be silently ignored")

        bad_deviation = copy.deepcopy(interpretation)
        bad_deviation["anomalies"][0]["deviation"] = 1.0
        write(work / "bad-deviation.json", bad_deviation)
        rejected = run(["validate", "--case", str(case_path), "--interpretation", str(work / "bad-deviation.json"), "--out", str(work / "a.json")], 1)
        assert any("deviation" in message and "!= recomputed" in message for message in rejected["errors"])
        passed.append("anomaly deviation must match recomputed |z|")

        fabricated_cause = copy.deepcopy(interpretation)
        fabricated_cause["causes"][0]["supporting_evidence"] = [{"quote": "the detector was definitely replaced", "locator": "logs L1"}]
        write(work / "fabricated-cause.json", fabricated_cause)
        rejected = run(["validate", "--case", str(case_path), "--interpretation", str(work / "fabricated-cause.json"), "--out", str(work / "a.json")], 1)
        assert any("verbatim case evidence" in message for message in rejected["errors"])
        passed.append("cause without verbatim evidence rejected")

        vague = copy.deepcopy(interpretation)
        vague["recheck_steps"] = [{"step_id": "RC1", "action": "check data quality", "target": "the data", "purpose": "ensure quality"}]
        write(work / "vague.json", vague)
        rejected = run(["validate", "--case", str(case_path), "--interpretation", str(work / "vague.json"), "--out", str(work / "a.json")], 1)
        assert any("vague steps" in message for message in rejected["errors"])
        passed.append("vague recheck step without a real locator rejected")

        unlisted = copy.deepcopy(interpretation)
        unlisted["unexplained"] = []
        write(work / "unlisted.json", unlisted)
        rejected = run(["validate", "--case", str(case_path), "--interpretation", str(work / "unlisted.json"), "--out", str(work / "a.json")], 1)
        assert any("must be listed in unexplained" in message for message in rejected["errors"])
        passed.append("unexplained anomaly must be surfaced")

        hidden_issue = copy.deepcopy(interpretation)
        hidden_issue["data_issues"] = []
        write(work / "hidden-issue.json", hidden_issue)
        rejected = run(["validate", "--case", str(case_path), "--interpretation", str(work / "hidden-issue.json"), "--out", str(work / "a.json")], 1)
        assert any("not surfaced in data_issues" in message for message in rejected["errors"])
        passed.append("insufficient-replicate issue cannot be hidden")

        bad_address = copy.deepcopy(interpretation)
        bad_address["followups"][0]["addresses"] = ["C99"]
        write(work / "bad-address.json", bad_address)
        rejected = run(["validate", "--case", str(case_path), "--interpretation", str(work / "bad-address.json"), "--out", str(work / "a.json")], 1)
        assert any("addresses must reference" in message for message in rejected["errors"])
        passed.append("followup must address a real cause or flagged point")

        missing_section = copy.deepcopy(interpretation)
        del missing_section["followups"]
        write(work / "missing-section.json", missing_section)
        rejected = run(["validate", "--case", str(case_path), "--interpretation", str(work / "missing-section.json"), "--out", str(work / "a.json")], 1)
        assert any("missing interpretation section: followups" in message for message in rejected["errors"])
        passed.append("all five sections required")

        run(["stats", "--case", str(case_path), "--out", str(work / "stats-again.json")])
        assert hashlib.sha256(stats_path.read_bytes()).hexdigest() == hashlib.sha256((work / "stats-again.json").read_bytes()).hexdigest()
        passed.append("repeat stats byte-identical")

        partial = final_result(interpretation, audit)
        partial["status"] = "partial"
        write(work / "partial.json", partial)
        rejected = run(["check", "--case", str(case_path), "--audit", str(audit_path), "--result", str(work / "partial.json")], 1)
        assert any("partial or unfinished" in message for message in rejected["errors"])
        passed.append("partial delivery cannot pass the final gate")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
