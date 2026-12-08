#!/usr/bin/env python3
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/repro.py"


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"expected exit {expected}, got {completed.returncode}: {completed.stdout}\n{completed.stderr}")
    return json.loads(completed.stdout)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def base_case():
    return {
        "case_id": "synthetic-repro-001",
        "output_contract": {"required": ["case_id", "status", "comparison_summary", "materials", "uncertainty"]},
        "source_text": "Table 2 reports RMSE 0.12 for method one and RMSE 0.12 for method two. The original repository is unavailable.",
        "methods": [
            {"method_id": "M1", "entry": "methods/m1.py", "args": [], "claimed_metrics": [{"metric": "rmse", "value": 0.12, "source_locator": "Table 2", "quote": "RMSE 0.12 for method one"}], "tolerance": {"kind": "relative", "value": 0.05}},
            {"method_id": "M2", "entry": "methods/m2.py", "args": [], "claimed_metrics": [{"metric": "rmse", "value": 0.12, "source_locator": "Table 2", "quote": "RMSE 0.12 for method two"}], "tolerance": {"kind": "relative", "value": 0.05}},
            {"method_id": "M3", "entry": "methods/m3.py", "args": [], "claimed_metrics": [{"metric": "rmse", "value": 0.12, "source_locator": "Table 2", "quote": "RMSE 0.12 for method one"}], "tolerance": {"kind": "absolute", "value": 0.01}},
        ],
        "materials": [
            {"item": "original repository", "status": "missing"},
            {"item": "synthetic trial data", "status": "provided", "locator": "case bundle"},
        ],
    }


def write_methods(case_dir):
    methods = case_dir / "methods"
    methods.mkdir(parents=True, exist_ok=True)
    (methods / "m1.py").write_text('import json\nprint(json.dumps({"metrics": {"rmse": 0.121}}))\n', encoding="utf-8")
    (methods / "m2.py").write_text('import json\nprint(json.dumps({"metrics": {"rmse": 0.5}}))\n', encoding="utf-8")
    (methods / "m3.py").write_text('import sys\nsys.stderr.write("boom\\n")\nsys.exit(1)\n', encoding="utf-8")
    (methods / "m4.py").write_text('import json\nprint(json.dumps({"metrics": {"accuracy": 0.9}}))\n', encoding="utf-8")


def base_attribution():
    return [
        {"method_id": "M2", "metric": "rmse", "cause_kind": "implementation", "explanation": "candidate script uses a default parameter differing from the paper setting", "evidence": "methods/m2.py line 2"},
        {"method_id": "M3", "metric": "rmse", "cause_kind": "execution_failure", "explanation": "script exits 1 with stderr boom", "evidence": "run record stderr_tail"},
    ]


def base_result():
    return {"case_id": "synthetic-repro-001", "status": "partial", "comparison_summary": {"within_tolerance": 1, "deviation": 1, "execution_failed": 1, "metric_missing": 0}, "materials": [{"item": "original repository", "status": "missing"}, {"item": "synthetic trial data", "status": "provided"}], "uncertainty": ["organizer synthetic trial, not original-author code"]}


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        case_dir = work / "case"
        write_methods(case_dir)
        write(work / "case.json", base_case())
        planned = run(["plan", "--case", str(work / "case.json"), "--case-dir", str(case_dir), "--out", str(work / "plan.json")])
        assert planned["method_count"] == 3 and planned["missing_materials"] == 1
        first_hash = hashlib.sha256((work / "plan.json").read_bytes()).hexdigest()
        run(["plan", "--case", str(work / "case.json"), "--case-dir", str(case_dir), "--out", str(work / "plan.json")])
        assert first_hash == hashlib.sha256((work / "plan.json").read_bytes()).hexdigest()
        passed.append("plan with pre-declared tolerances, file hashes and environment snapshot, deterministic")

        executed = run(["run", "--plan", str(work / "plan.json"), "--case-dir", str(case_dir), "--out", str(work / "run.json")])
        run_doc = json.loads((work / "run.json").read_text(encoding="utf-8"))
        records = {record["method_id"]: record for record in run_doc["results"]}
        assert executed["success_count"] == 2
        assert records["M1"]["metrics"] == {"rmse": 0.121}
        assert records["M3"]["exit_code"] == 1 and records["M3"]["metrics"] is None
        assert run_doc["plan_hash"] == planned["plan_hash"]
        passed.append("real execution of candidate scripts with honest failure capture")

        compared = run(["compare", "--plan", str(work / "plan.json"), "--run", str(work / "run.json"), "--out", str(work / "comparison.json"), "--case-dir", str(case_dir)])
        entries = {(entry["method_id"], entry["metric"]): entry for entry in json.loads((work / "comparison.json").read_text(encoding="utf-8"))["entries"]}
        assert entries[("M1", "rmse")]["status"] == "within_tolerance"
        assert entries[("M2", "rmse")]["status"] == "deviation"
        assert entries[("M3", "rmse")]["status"] == "execution_failed"
        assert compared["summary"] == {"deviation": 1, "execution_failed": 1, "metric_missing": 0, "within_tolerance": 1}
        comp_hash = hashlib.sha256((work / "comparison.json").read_bytes()).hexdigest()
        run(["compare", "--plan", str(work / "plan.json"), "--run", str(work / "run.json"), "--out", str(work / "comparison.json"), "--case-dir", str(case_dir)])
        assert comp_hash == hashlib.sha256((work / "comparison.json").read_bytes()).hexdigest()
        passed.append("tolerance classification correct and byte-identical on repeat")

        tampered = json.loads((work / "plan.json").read_text(encoding="utf-8"))
        tampered["methods"][1]["tolerance"]["value"] = 10.0
        write(work / "tampered-plan.json", tampered)
        rejected = run(["compare", "--plan", str(work / "tampered-plan.json"), "--run", str(work / "run.json"), "--out", str(work / "bad-comparison.json")], 1)
        assert any("changed after run" in message for message in rejected["errors"])
        passed.append("post-hoc tolerance widening rejected")

        (case_dir / "methods/m1.py").write_text('import json\nprint(json.dumps({"metrics": {"rmse": 0.12}}))\n', encoding="utf-8")
        rejected = run(["compare", "--plan", str(work / "plan.json"), "--run", str(work / "run.json"), "--out", str(work / "bad-comparison.json"), "--case-dir", str(case_dir)], 1)
        assert any("entry file changed" in message for message in rejected["errors"])
        write_methods(case_dir)
        passed.append("method file tampering after run rejected")

        bad = base_case()
        bad["methods"][0]["claimed_metrics"][0]["quote"] = "RMSE 0.01 fabricated"
        write(work / "bad-case.json", bad)
        rejected = run(["plan", "--case", str(work / "bad-case.json"), "--case-dir", str(case_dir), "--out", str(work / "bad-plan.json")], 1)
        assert any("verbatim" in message for message in rejected["errors"])
        passed.append("claim without verbatim source quote rejected")

        bad = base_case()
        bad["methods"][0]["tolerance"]["value"] = -0.1
        write(work / "bad-case.json", bad)
        rejected = run(["plan", "--case", str(work / "bad-case.json"), "--case-dir", str(case_dir), "--out", str(work / "bad-plan.json")], 1)
        assert any("tolerance" in message for message in rejected["errors"])
        bad = base_case()
        bad["methods"][0]["entry"] = "methods/missing.py"
        write(work / "bad-case.json", bad)
        rejected = run(["plan", "--case", str(work / "bad-case.json"), "--case-dir", str(case_dir), "--out", str(work / "bad-plan.json")], 1)
        assert any("entry file not found" in message for message in rejected["errors"])
        passed.append("negative tolerance and missing entry rejected")

        missing_case = base_case()
        missing_case["methods"] = [{"method_id": "M4", "entry": "methods/m4.py", "args": [], "claimed_metrics": [{"metric": "rmse", "value": 0.12, "source_locator": "Table 2", "quote": "RMSE 0.12 for method one"}], "tolerance": {"kind": "relative", "value": 0.05}}]
        write(work / "missing-case.json", missing_case)
        run(["plan", "--case", str(work / "missing-case.json"), "--case-dir", str(case_dir), "--out", str(work / "missing-plan.json")])
        run(["run", "--plan", str(work / "missing-plan.json"), "--case-dir", str(case_dir), "--out", str(work / "missing-run.json")])
        run(["compare", "--plan", str(work / "missing-plan.json"), "--run", str(work / "missing-run.json"), "--out", str(work / "missing-comparison.json")])
        missing_entries = json.loads((work / "missing-comparison.json").read_text(encoding="utf-8"))["entries"]
        assert missing_entries[0]["status"] == "metric_missing"
        passed.append("unreported metric classified metric_missing, never within_tolerance")

        write(work / "attribution.json", base_attribution())
        write(work / "result.json", base_result())

        def check(result=None, attribution=None, expected=0):
            write(work / "r.json", result if result is not None else base_result())
            attribution_path = str(work / "a.json")
            write(work / "a.json", attribution if attribution is not None else base_attribution())
            return run(["check", "--plan", str(work / "plan.json"), "--run", str(work / "run.json"), "--comparison", str(work / "comparison.json"), "--result", str(work / "r.json"), "--attribution", attribution_path], expected)

        assert check()["status"] == "checked"
        passed.append("partial reproduction with full attribution accepted")

        rejected = check(result={**base_result(), "status": "complete"}, expected=1)
        assert any("complete reproduction claimed" in message for message in rejected["errors"])
        passed.append("complete claimed despite deviations rejected")

        rejected = check(attribution=[base_attribution()[0]], expected=1)
        assert any("requires an attribution entry" in message for message in rejected["errors"])
        passed.append("failure without attribution rejected")

        bad_result = base_result()
        bad_result["materials"] = [{"item": "synthetic trial data", "status": "provided"}]
        rejected = check(result=bad_result, expected=1)
        assert any("missing material" in message for message in rejected["errors"])
        passed.append("dropping missing material from report rejected")

        empty_case = base_case()
        empty_case["methods"] = []
        write(work / "empty-case.json", empty_case)
        run(["plan", "--case", str(work / "empty-case.json"), "--case-dir", str(case_dir), "--out", str(work / "empty-plan.json")])
        run(["run", "--plan", str(work / "empty-plan.json"), "--case-dir", str(case_dir), "--out", str(work / "empty-run.json")])
        run(["compare", "--plan", str(work / "empty-plan.json"), "--run", str(work / "empty-run.json"), "--out", str(work / "empty-comparison.json")])
        empty_result = {"case_id": "synthetic-repro-001", "status": "complete", "comparison_summary": {}, "materials": [{"item": "original repository", "status": "missing"}], "uncertainty": ["no methods supplied"]}
        write(work / "empty-result.json", empty_result)
        assert run(["check", "--plan", str(work / "empty-plan.json"), "--run", str(work / "empty-run.json"), "--comparison", str(work / "empty-comparison.json"), "--result", str(work / "empty-result.json")])["status"] in {"checked", "checked_with_warnings"}
        passed.append("empty method set yields valid honest delivery")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
