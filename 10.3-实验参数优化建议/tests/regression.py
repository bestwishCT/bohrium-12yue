#!/usr/bin/env python3
"""Synthetic regression suite for the bounded parameter-advice skill.

All fixtures below are synthetic illustrations, not official case answers.
Run: python3 tests/regression.py  (exit 0 when every group passes)
"""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/optimize.py"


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
        "required": ["case_id", "status", "proposal", "grid_size", "feasible_values", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "proposal": {"type": "object"},
            "grid_size": {"type": "integer"},
            "feasible_values": {"type": "object"},
            "uncertainty": {"type": "array"},
        },
    }


def base_case():
    return {
        "case_id": "synthetic-params-001",
        "parameters": [
            {"name": "temperature", "unit": "C", "domain": [60, 70, 80, 90, 100]},
            {"name": "time", "unit": "h", "domain": [1, 2, 3]},
        ],
        "limits": {
            "device": {"temperature": [20, 90]},
            "material": {"temperature_max": 85},
            "safety": {"temperature_max": 80},
        },
        "responses": [{"metric_id": "yield", "unit": "%", "direction": "maximize",
                       "measurement": "HPLC peak area ratio against standard", "acceptable_variation": 2}],
        "history": [
            {"run_id": "h1", "params": {"temperature": 70, "time": 2}, "responses": {"yield": 55}},
            {"run_id": "h2", "params": {"temperature": 80, "time": 2}, "responses": {"yield": 62}},
            {"run_id": "h3", "params": {"temperature": 60, "time": 1}, "responses": {"yield": 40}},
        ],
        "costs": {"machine_hour_rate": 50, "machine_hours_per_run": 2, "consumables_per_run": 30,
                  "budget": 3000, "max_runs": 20, "time_window_hours": 40},
        "sources": [
            {"source_id": "manual", "text": "Device oven-01 operating window 20-90 C; material liner rated to 85 C; safety policy caps temperature at 80 C."},
            {"source_id": "lit", "text": "Prior runs show yield rising with temperature up to 80 C. Routine runs use 2 h reaction time."},
        ],
        "output_contract": schema(),
    }


def base_proposal():
    return {
        "status": "executable",
        "recommendations": [
            {"param": "temperature", "value": 80, "unit": "C",
             "basis": {"quote": "safety policy caps temperature at 80 C", "source": "manual"},
             "constraint_check": {"lower": 20, "upper": 80, "within": True},
             "response_link": {"metric_id": "yield", "expected_effect": "higher yield within the safe window",
                               "kind": "predicted", "uncertainty": "±3 percentage points from history spread",
                               "history_refs": ["h1", "h2"]}},
            {"param": "time", "value": 2, "unit": "h",
             "basis": {"quote": "Routine runs use 2 h reaction time", "source": "lit"},
             "constraint_check": {"lower": None, "upper": None, "within": True},
             "response_link": {"metric_id": "yield", "expected_effect": "matches routine conversion time",
                               "kind": "predicted", "uncertainty": "±2 percentage points", "history_refs": ["h1"]}},
        ],
        "search_strategy": {"method": "grid", "initial_points": [{"temperature": 70, "time": 2}],
                            "rounds": 1, "points_per_round": 9,
                            "stopping_criterion": "complete the 3x3 feasible grid; stop when all points are measured"},
        "budget_plan": {"n_runs": 9, "per_run_cost": 130, "total_cost": 1170, "total_hours": 18},
        "confirmation_items": [],
    }


def final_result(proposal, audit):
    return {"case_id": audit["case_id"], "status": "complete", "proposal": copy.deepcopy(proposal),
            "grid_size": audit["computed"]["grid_size"], "feasible_values": copy.deepcopy(audit["computed"]["feasible_values"]),
            "uncertainty": ["predictions are extrapolations from three history runs"]}


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        case = base_case()
        proposal = base_proposal()
        case_path = work / "case.json"
        write(case_path, case)
        domains_path = work / "domains.json"
        computed = run(["domains", "--case", str(case_path), "--out", str(domains_path)])
        assert computed["status"] == "ok" and computed["grid_size"] == 9
        assert computed["feasible_values"]["temperature"] == [60, 70, 80]
        assert computed["feasible_values"]["time"] == [1, 2, 3]
        passed.append("domains intersect device/material/safety bounds with finite domain")

        proposal_path = work / "proposal.json"
        write(proposal_path, proposal)
        audit_path = work / "audit.json"
        validated = run(["validate", "--case", str(case_path), "--proposal", str(proposal_path), "--out", str(audit_path)])
        assert validated["status"] == "executable", validated
        assert validated["computed"]["per_run_cost"] == 130 and validated["computed"]["total_cost"] == 1170
        passed.append("valid proposal passes; cost arithmetic recomputed from the case contract")

        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        result_path = work / "result.json"
        write(result_path, final_result(proposal, audit))
        checked = run(["check", "--case", str(case_path), "--audit", str(audit_path), "--result", str(result_path)])
        assert checked["status"] == "checked", checked
        passed.append("valid delivery passes schema and revalidation gate")

        over = copy.deepcopy(proposal)
        over["recommendations"][0]["value"] = 90
        over["recommendations"][0]["constraint_check"] = {"lower": 20, "upper": 80, "within": False}
        write(work / "over.json", over)
        rejected = run(["validate", "--case", str(case_path), "--proposal", str(work / "over.json"), "--out", str(work / "a.json")], 1)
        assert any("outside feasible domain" in message for message in rejected["errors"])
        passed.append("value excluded by safety bound refused")

        off_domain = copy.deepcopy(proposal)
        off_domain["recommendations"][0]["value"] = 75
        write(work / "off-domain.json", off_domain)
        rejected = run(["validate", "--case", str(case_path), "--proposal", str(work / "off-domain.json"), "--out", str(work / "a.json")], 1)
        assert any("outside feasible domain" in message for message in rejected["errors"])
        passed.append("value outside the finite domain refused even within bounds")

        held = copy.deepcopy(proposal)
        held["status"] = "needs_confirmation"
        held["recommendations"][0]["value"] = 90
        held["recommendations"][0]["status"] = "needs_human_confirmation"
        held["recommendations"][0]["constraint_check"] = {"lower": 20, "upper": 80, "within": False}
        held["confirmation_items"] = [{"item_id": "K1", "topic": "safety", "blocking": True,
                                       "description": "temperature 90 C exceeds the 80 C safety cap; safety officer must confirm"}]
        write(work / "held.json", held)
        validated = run(["validate", "--case", str(case_path), "--proposal", str(work / "held.json"), "--out", str(work / "audit-nc.json")])
        assert validated["status"] == "needs_confirmation"
        audit_nc = json.loads((work / "audit-nc.json").read_text(encoding="utf-8"))
        upgraded = final_result(held, audit_nc)
        upgraded["proposal"]["status"] = "executable"
        write(work / "upgraded.json", upgraded)
        rejected = run(["check", "--case", str(case_path), "--audit", str(work / "audit-nc.json"), "--result", str(work / "upgraded.json")], 1)
        assert rejected["errors"]
        write(work / "nc-result.json", final_result(held, audit_nc))
        run(["check", "--case", str(case_path), "--audit", str(work / "audit-nc.json"), "--result", str(work / "nc-result.json")])
        passed.append("over-domain value allowed only as needs_confirmation; upgrade rejected")

        lying = copy.deepcopy(proposal)
        lying["recommendations"][0]["constraint_check"] = {"lower": 20, "upper": 90, "within": True}
        write(work / "lying.json", lying)
        rejected = run(["validate", "--case", str(case_path), "--proposal", str(work / "lying.json"), "--out", str(work / "a.json")], 1)
        assert any("!= recomputed bound" in message for message in rejected["errors"])
        passed.append("constraint_check must match recomputed bounds")

        fabricated = copy.deepcopy(proposal)
        fabricated["recommendations"][0]["basis"]["quote"] = "the manual recommends 300 C"
        write(work / "fabricated.json", fabricated)
        rejected = run(["validate", "--case", str(case_path), "--proposal", str(work / "fabricated.json"), "--out", str(work / "a.json")], 1)
        assert any("verbatim" in message for message in rejected["errors"])
        passed.append("fabricated basis quote rejected")

        fake_measured = copy.deepcopy(proposal)
        fake_measured["recommendations"][0]["response_link"] = {"metric_id": "yield", "expected_effect": "measured yield",
                                                                "kind": "measured", "value": 99, "history_refs": ["h1"]}
        write(work / "fake-measured.json", fake_measured)
        rejected = run(["validate", "--case", str(case_path), "--proposal", str(work / "fake-measured.json"), "--out", str(work / "a.json")], 1)
        assert any("do not fabricate experimental results" in message for message in rejected["errors"])
        passed.append("fabricated measured result rejected")

        real_measured = copy.deepcopy(proposal)
        real_measured["recommendations"][0]["response_link"] = {"metric_id": "yield", "expected_effect": "matches history run h2",
                                                                "kind": "measured", "value": 62, "history_refs": ["h2"]}
        write(work / "real-measured.json", real_measured)
        run(["validate", "--case", str(case_path), "--proposal", str(work / "real-measured.json"), "--out", str(work / "a2.json")])
        passed.append("measured claim accepted only when traceable to history")

        no_stop = copy.deepcopy(proposal)
        no_stop["search_strategy"]["stopping_criterion"] = ""
        write(work / "no-stop.json", no_stop)
        rejected = run(["validate", "--case", str(case_path), "--proposal", str(work / "no-stop.json"), "--out", str(work / "a.json")], 1)
        assert any("stopping_criterion required" in message for message in rejected["errors"])
        bad_initial = copy.deepcopy(proposal)
        bad_initial["search_strategy"]["initial_points"] = [{"temperature": 90, "time": 2}]
        write(work / "bad-initial.json", bad_initial)
        rejected = run(["validate", "--case", str(case_path), "--proposal", str(work / "bad-initial.json"), "--out", str(work / "a.json")], 1)
        assert any("initial_points" in message and "outside feasible domain" in message for message in rejected["errors"])
        passed.append("search strategy needs stopping criterion and feasible initial points")

        bad_math = copy.deepcopy(proposal)
        bad_math["budget_plan"]["total_cost"] = 999
        write(work / "bad-math.json", bad_math)
        rejected = run(["validate", "--case", str(case_path), "--proposal", str(work / "bad-math.json"), "--out", str(work / "a.json")], 1)
        assert any("!= recomputed" in message for message in rejected["errors"])
        bad_runs = copy.deepcopy(proposal)
        bad_runs["budget_plan"]["n_runs"] = 8
        write(work / "bad-runs.json", bad_runs)
        rejected = run(["validate", "--case", str(case_path), "--proposal", str(work / "bad-runs.json"), "--out", str(work / "a.json")], 1)
        assert any("rounds*points_per_round" in message for message in rejected["errors"])
        passed.append("budget arithmetic and run-count consistency enforced")

        tight_case = base_case()
        tight_case["costs"]["budget"] = 500
        write(work / "tight-case.json", tight_case)
        rejected = run(["validate", "--case", str(work / "tight-case.json"), "--proposal", str(proposal_path), "--out", str(work / "a.json")], 1)
        assert any("exceeds budget" in message for message in rejected["errors"])
        tight_proposal = copy.deepcopy(proposal)
        tight_proposal["status"] = "needs_confirmation"
        tight_proposal["confirmation_items"] = [{"item_id": "K2", "topic": "budget", "blocking": True,
                                                 "description": "total cost 1170 exceeds budget 500; sponsor decision needed"}]
        write(work / "tight-proposal.json", tight_proposal)
        validated = run(["validate", "--case", str(work / "tight-case.json"), "--proposal", str(work / "tight-proposal.json"), "--out", str(work / "a3.json")])
        assert validated["status"] == "needs_confirmation"
        passed.append("budget overrun refused or held as blocking confirmation")

        conflict_case = base_case()
        conflict_case["limits"]["safety"]["temperature_max"] = 50
        write(work / "conflict-case.json", conflict_case)
        conflict_domains = run(["domains", "--case", str(work / "conflict-case.json"), "--out", str(work / "conflict-domains.json")])
        assert conflict_domains["status"] == "infeasible" and conflict_domains["grid_size"] == 0
        assert conflict_domains["conflicts"]
        fabricated_fix = copy.deepcopy(proposal)
        write(work / "fabricated-fix.json", fabricated_fix)
        rejected = run(["validate", "--case", str(work / "conflict-case.json"), "--proposal", str(work / "fabricated-fix.json"), "--out", str(work / "a.json")], 1)
        assert any("feasible domain is empty" in message for message in rejected["errors"])
        honest = {"status": "infeasible", "recommendations": [], "confirmation_items": [],
                  "conflict_explanation": "temperature: no domain value (60-100 C) satisfies the safety cap of 50 C; relax the cap or change material"}
        write(work / "honest.json", honest)
        validated = run(["validate", "--case", str(work / "conflict-case.json"), "--proposal", str(work / "honest.json"), "--out", str(work / "a4.json")])
        assert validated["status"] == "infeasible"
        passed.append("empty feasible domain handled honestly; fabricated workable values refused")

        empty_case = base_case()
        empty_case["parameters"] = []
        write(work / "empty-case.json", empty_case)
        rejected = run(["domains", "--case", str(work / "empty-case.json"), "--out", str(work / "empty-domains.json")], 1)
        assert any("no parameters defined" in message for message in rejected["errors"])
        passed.append("empty parameter input rejected honestly")

        run(["domains", "--case", str(case_path), "--out", str(work / "domains-again.json")])
        assert hashlib.sha256(domains_path.read_bytes()).hexdigest() == hashlib.sha256((work / "domains-again.json").read_bytes()).hexdigest()
        passed.append("repeat domain computation byte-identical")

        partial = final_result(proposal, audit)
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
