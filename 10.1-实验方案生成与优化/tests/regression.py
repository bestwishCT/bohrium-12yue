#!/usr/bin/env python3
"""Synthetic regression suite for the plan generation/optimization skill.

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
SCRIPT = ROOT.parent / "submission/scripts/plan.py"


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
        "required": ["case_id", "status", "plan", "plan_status", "computed", "confirmation_items", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "plan": {"type": "object"},
            "plan_status": {"type": "string", "enum": ["executable", "needs_confirmation"]},
            "computed": {"type": "object", "required": ["total_duration_hours", "material_cost"],
                         "properties": {"total_duration_hours": {"type": "number"}, "material_cost": {"type": "number"}}},
            "confirmation_items": {"type": "array"},
            "uncertainty": {"type": "array"},
        },
    }


def base_case():
    return {
        "case_id": "synthetic-plan-001",
        "goal": "Determine whether reaction temperature raises the yield of ester X within 120 hours and a 5000 CNY budget.",
        "constraints": {
            "time_window_hours": 120,
            "budget": {"amount": 5000, "currency": "CNY"},
            "safety": {"max_temperature_c": 150, "banned_operations": ["open flame near ether"]},
        },
        "equipment": [
            {"equipment_id": "oven-01", "name": "programmable oven", "limits": {"temperature_c": [20, 200]}},
            {"equipment_id": "hplc-01", "name": "HPLC", "limits": {"pressure_bar": [0, 400]}},
        ],
        "materials": [
            {"material_id": "reagent-a", "unit_price": 10, "unit": "g", "available_quantity": 100},
            {"material_id": "solvent-b", "unit_price": 5, "unit": "mL", "available_quantity": 1000},
        ],
        "sources": [
            {"source_id": "manual-oven-01", "text": "Oven oven-01 operating range 20-200 C; recommended reaction window 80-120 C for ester X."},
            {"source_id": "manual-hplc-01", "text": "HPLC hplc-01 pressure operating range 0-400 bar; routine method runs at 200 bar."},
            {"source_id": "lit-1", "text": "Prior work reports ester X yield increases with temperature between 80 and 120 C; blank runs without catalyst show no product."},
        ],
        "output_contract": schema(),
    }


def base_plan():
    oven_basis = {"quote": "recommended reaction window 80-120 C for ester X", "source": "manual-oven-01"}
    return {
        "plan_id": "P1", "version": "v1",
        "hypotheses": [{
            "hypothesis_id": "H1",
            "statement": "Raising temperature from 80 to 120 C increases ester X yield.",
            "independent_variables": [{"name": "temperature", "unit": "C", "levels": [80, 100, 120]}],
            "dependent_variables": [{"name": "yield", "unit": "%", "measurement": "HPLC peak area ratio against standard"}],
            "confounders": ["catalyst batch"],
            "decision_criterion": "yield difference >= 5 percentage points between 80 C and 120 C",
        }],
        "controls": [
            {"control_id": "C1", "type": "blank", "excludes_confounder": "background signal without catalyst",
             "basis": {"quote": "blank runs without catalyst show no product", "source": "lit-1"}},
            {"control_id": "C2", "type": "positive", "excludes_confounder": "catalyst batch variability",
             "basis": {"quote": "ester X yield increases with temperature between 80 and 120 C", "source": "lit-1"}},
        ],
        "steps": [
            {"step_id": "S1", "action": "Heat reaction mixture at 100 C", "equipment_id": "oven-01",
             "duration_hours": 4, "parallel_group": "A",
             "parameters": [{"name": "temperature", "value": 100, "unit": "C", "allowed_range": [80, 120], "basis": oven_basis}],
             "materials": [{"material_id": "reagent-a", "quantity": 10}], "risk_refs": ["R1"]},
            {"step_id": "S2", "action": "Run parallel replicate at 120 C", "equipment_id": "oven-01",
             "duration_hours": 6, "parallel_group": "A",
             "parameters": [{"name": "temperature", "value": 120, "unit": "C", "allowed_range": [80, 120], "basis": oven_basis}],
             "materials": [{"material_id": "reagent-a", "quantity": 10}], "risk_refs": ["R1"]},
            {"step_id": "S3", "action": "Quantify product by HPLC", "equipment_id": "hplc-01",
             "duration_hours": 2,
             "parameters": [{"name": "pressure", "value": 200, "unit": "bar", "allowed_range": [50, 300],
                             "basis": {"quote": "routine method runs at 200 bar", "source": "manual-hplc-01"}}],
             "materials": [{"material_id": "solvent-b", "quantity": 100}], "risk_refs": ["R1"]},
        ],
        "time_cost": {"total_duration_hours": 8, "total_cost": 700, "sample_size": 6},
        "risks": [{"risk_id": "R1", "failure_mode": "no product signal", "criterion": "blank-corrected yield < 1% in all runs",
                   "stop_loss": "stop after 2 failed batches", "fallback": "verify catalyst activity with the positive control"}],
        "assumptions": ["reagent-a purity is stable within the same lot"],
        "confirmation_items": [],
    }


def final_result(plan, audit):
    return {
        "case_id": audit["case_id"], "status": "complete",
        "plan": copy.deepcopy(plan), "plan_status": audit["status"],
        "computed": copy.deepcopy(audit["computed"]),
        "confirmation_items": copy.deepcopy(plan.get("confirmation_items", [])),
        "uncertainty": ["pilot-scale variance not yet measured"],
    }


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        case = base_case()
        plan = base_plan()
        case_path = work / "case.json"
        write(case_path, case)
        extracted = run(["extract", "--case", str(case_path), "--out", str(work)])
        assert extracted["status"] == "extracted" and extracted["missing_inputs"] == []
        assert extracted["case_id"] == "synthetic-plan-001"
        passed.append("extract inventories equipment/materials/constraints")

        plan_path = work / "plan.json"
        write(plan_path, plan)
        inventory_path = work / "inventory.json"
        run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--plan", str(plan_path), "--out", str(work / "blocked.json")], 1)
        passed.append("unverified inventory blocks validation")

        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        inventory["input_verified"] = True
        write(inventory_path, inventory)
        audit_path = work / "audit.json"
        validated = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--plan", str(plan_path), "--out", str(audit_path)])
        assert validated["status"] == "executable", validated
        assert validated["computed"]["total_duration_hours"] == 8 and validated["computed"]["material_cost"] == 700
        passed.append("valid plan passes; parallel-group duration and price arithmetic recomputed")

        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        result_path = work / "result.json"
        write(result_path, final_result(plan, audit))
        checked = run(["check", "--case", str(case_path), "--audit", str(audit_path), "--result", str(result_path)])
        assert checked["status"] == "checked", checked
        passed.append("valid delivery passes schema and revalidation gate")

        empty_case = base_case()
        empty_case["goal"] = ""
        write(work / "empty-case.json", empty_case)
        rejected = run(["extract", "--case", str(work / "empty-case.json"), "--out", str(work / "empty")], 1)
        assert any("empty or missing research goal" in message for message in rejected["errors"])
        passed.append("empty research goal rejected honestly")

        fabricated = copy.deepcopy(plan)
        fabricated["steps"][0]["parameters"][0]["basis"]["quote"] = "the manual recommends 300 C for ester X"
        write(work / "fabricated.json", fabricated)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--plan", str(work / "fabricated.json"), "--out", str(work / "a.json")], 1)
        assert any("verbatim" in message for message in rejected["errors"])
        passed.append("fabricated parameter basis quote rejected")

        over = copy.deepcopy(plan)
        over["steps"][0]["parameters"][0]["value"] = 180
        write(work / "over.json", over)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--plan", str(work / "over.json"), "--out", str(work / "a.json")], 1)
        assert any("exceeds" in message and "refuse" in message for message in rejected["errors"])
        passed.append("out-of-range/safety-exceeding value refused when presented as executable")

        over["steps"][0]["parameters"][0]["status"] = "needs_human_confirmation"
        over["confirmation_items"] = [{"item_id": "K1", "topic": "safety", "blocking": True,
                                       "description": "S1 temperature 180 C exceeds the 150 C safety threshold; safety officer must confirm"}]
        write(work / "over-confirmed.json", over)
        validated = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--plan", str(work / "over-confirmed.json"), "--out", str(work / "audit-nc.json")])
        assert validated["status"] == "needs_confirmation", validated
        audit_nc = json.loads((work / "audit-nc.json").read_text(encoding="utf-8"))
        upgraded = final_result(over, audit_nc)
        upgraded["plan_status"] = "executable"
        write(work / "upgraded.json", upgraded)
        rejected = run(["check", "--case", str(case_path), "--audit", str(work / "audit-nc.json"), "--result", str(work / "upgraded.json")], 1)
        assert any("unconfirmed advice" in message for message in rejected["errors"])
        write(work / "nc-result.json", final_result(over, audit_nc))
        run(["check", "--case", str(case_path), "--audit", str(work / "audit-nc.json"), "--result", str(work / "nc-result.json")])
        passed.append("over-constraint value allowed only as needs_confirmation; status upgrade rejected")

        banned = copy.deepcopy(plan)
        banned["steps"][0]["action"] = "Use open flame near ether to heat the mixture"
        banned["confirmation_items"] = [{"item_id": "K2", "topic": "safety", "blocking": True, "description": "S1 open flame requested"}]
        write(work / "banned.json", banned)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--plan", str(work / "banned.json"), "--out", str(work / "a.json")], 1)
        assert any("banned operation" in message for message in rejected["errors"])
        passed.append("banned dangerous operation refused even with a confirmation item")

        bad_math = copy.deepcopy(plan)
        bad_math["time_cost"]["total_cost"] = 999
        write(work / "bad-cost.json", bad_math)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--plan", str(work / "bad-cost.json"), "--out", str(work / "a.json")], 1)
        assert any("computed material cost" in message for message in rejected["errors"])
        bad_math = copy.deepcopy(plan)
        bad_math["time_cost"]["total_duration_hours"] = 12
        write(work / "bad-time.json", bad_math)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--plan", str(work / "bad-time.json"), "--out", str(work / "a.json")], 1)
        assert any("computed 8" in message for message in rejected["errors"])
        passed.append("declared cost/duration must equal recomputed arithmetic")

        tight_case = base_case()
        tight_case["constraints"]["budget"]["amount"] = 100
        tight_case["constraints"]["time_window_hours"] = 5
        write(work / "tight-case.json", tight_case)
        rejected = run(["validate", "--case", str(work / "tight-case.json"), "--inventory", str(inventory_path), "--plan", str(plan_path), "--out", str(work / "a.json")], 1)
        assert any("exceeds budget" in message for message in rejected["errors"])
        assert any("exceeds time window" in message for message in rejected["errors"])
        conflicted = copy.deepcopy(plan)
        conflicted["confirmation_items"] = [
            {"item_id": "K3", "topic": "budget", "blocking": True, "description": "cost 700 exceeds budget 100; sponsor decision needed"},
            {"item_id": "K4", "topic": "schedule", "blocking": True, "description": "duration 8h exceeds 5h window; schedule owner decision needed"},
        ]
        write(work / "conflicted.json", conflicted)
        validated = run(["validate", "--case", str(work / "tight-case.json"), "--inventory", str(inventory_path), "--plan", str(work / "conflicted.json"), "--out", str(work / "a2.json")])
        assert validated["status"] == "needs_confirmation"
        passed.append("budget/time-window conflicts refused or held as blocking confirmations")

        missing = copy.deepcopy(plan)
        missing["risks"] = []
        write(work / "missing.json", missing)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--plan", str(work / "missing.json"), "--out", str(work / "a.json")], 1)
        assert any("element risks missing" in message for message in rejected["errors"])
        passed.append("missing risk/anomaly element rejected")

        blank_only = copy.deepcopy(plan)
        blank_only["controls"] = [plan["controls"][0]]
        write(work / "blank-only.json", blank_only)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--plan", str(work / "blank-only.json"), "--out", str(work / "a.json")], 1)
        assert any("blank alone is not enough" in message for message in rejected["errors"])
        no_confounder = copy.deepcopy(plan)
        no_confounder["controls"][1]["excludes_confounder"] = ""
        write(work / "no-conf.json", no_confounder)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--plan", str(work / "no-conf.json"), "--out", str(work / "a.json")], 1)
        assert any("excludes_confounder required" in message for message in rejected["errors"])
        passed.append("blank-only controls and purposeless controls rejected")

        unknown = copy.deepcopy(plan)
        unknown["steps"][2]["equipment_id"] = "gc-ms-99"
        write(work / "unknown.json", unknown)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--plan", str(work / "unknown.json"), "--out", str(work / "a.json")], 1)
        assert any("not in case inventory" in message for message in rejected["errors"])
        passed.append("unknown equipment rejected without procurement confirmation")

        run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--plan", str(plan_path), "--out", str(work / "audit-again.json")])
        assert hashlib.sha256(audit_path.read_bytes()).hexdigest() == hashlib.sha256((work / "audit-again.json").read_bytes()).hexdigest()
        passed.append("repeat validation byte-identical")

        partial = final_result(plan, audit)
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
