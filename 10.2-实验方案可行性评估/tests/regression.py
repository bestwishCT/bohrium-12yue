#!/usr/bin/env python3
"""Synthetic regression suite for the versioned feasibility-review skill.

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
SCRIPT = ROOT.parent / "submission/scripts/feasibility.py"
CATEGORIES = ("hypotheses_variables", "controls", "equipment_materials", "time_cost", "parameter_ranges", "risk_anomaly", "ethics_safety")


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
        "required": ["case_id", "status", "reviews", "computed", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "reviews": {"type": "array", "minItems": 2},
            "computed": {"type": "object"},
            "uncertainty": {"type": "array"},
        },
    }


def sections_v1():
    return {
        "hypotheses_variables": "H1: temperature raises yield; independent variable temperature (C), dependent yield (%).",
        "controls": "Blank and positive control included to exclude background and batch effects.",
        "equipment_materials": "Uses oven-01 and 50 g reagent-a from existing stock.",
        "time_cost": "Equipment 4 days, labor 6 days, waiting 3 days, detection 2 days.",
        "parameter_ranges": "Reaction temperature 120 C within oven range 20-250 C.",
        "risk_anomaly": "If no signal in two batches, stop and verify catalyst.",
        "ethics_safety": "No animal or human samples; standard chemical hygiene applies.",
    }


def sections_v2():
    sections = sections_v1()
    sections["equipment_materials"] = "Uses oven-01 and 5 kit-b units to be procured."
    sections["parameter_ranges"] = "Reaction temperature 300 C proposed for faster conversion."
    sections["risk_anomaly"] = ""
    sections["ethics_safety"] = "Animal work approved under protocol A-2024-01; hygiene per SOP."
    return sections


def base_case():
    time_components = {"equipment_days": 4, "labor_days": 6, "waiting_days": 3, "detection_days": 2}
    return {
        "case_id": "synthetic-feasibility-001",
        "plans": [{"plan_id": "P1", "versions": [
            {"version": "v1", "sections": sections_v1(),
             "requirements": {"equipment": [{"equipment_id": "oven-01"}],
                              "materials": [{"material_id": "reagent-a", "quantity": 50, "need_by_day": 10}],
                              "parameters": [{"name": "temperature", "value": 120, "unit": "C"}],
                              "samples": {"count": 30, "involves": "none"}, "start_day": 5},
             "time_components": dict(time_components)},
            {"version": "v2", "sections": sections_v2(),
             "requirements": {"equipment": [{"equipment_id": "oven-01"}],
                              "materials": [{"material_id": "kit-b", "quantity": 5, "need_by_day": 20}],
                              "parameters": [{"name": "temperature", "value": 300, "unit": "C"}],
                              "samples": {"count": 30, "involves": "animal"}, "start_day": 5},
             "time_components": dict(time_components)},
        ]}],
        "resources": {
            "equipment": [{"equipment_id": "oven-01", "available_from_day": 2, "limits": {"temperature_c": [20, 250]}},
                          {"equipment_id": "hplc-01", "available_from_day": 3, "limits": {"pressure_bar": [0, 400]}}],
            "materials": [{"material_id": "reagent-a", "stock": 100, "lead_time_days": 7, "order_day": 0},
                          {"material_id": "kit-b", "stock": 0, "lead_time_days": 14, "order_day": 0}],
            "ethics": {"animal": "approved", "human": "not_submitted"},
            "safety": {"max_temperature_c": 200},
            "window_end_day": 40,
        },
        "output_contract": schema(),
    }


def item(plan_id, version, category, verdict, quote, evidence_quote, basis, **extra):
    payload = {"item_id": f"{plan_id}-{version}-{category}", "category": category, "verdict": verdict,
               "locator": {"section": category, "quote": quote},
               "evidence": [{"quote": evidence_quote}] if evidence_quote else [],
               "basis": basis, "conditions": [], "required_action": "", "missing_fields": [], "reason": ""}
    payload.update(extra)
    return payload


def base_reviews():
    v1_sections = sections_v1()
    v1_items = [item("P1", "v1", name, "pass", v1_sections[name][:40], v1_sections[name][:40], "plan section + resource inventory") for name in CATEGORIES]
    v1 = {"plan_id": "P1", "version": "v1", "items": v1_items,
          "resource_claims": [
              {"kind": "equipment", "id": "oven-01", "claimed_status": "available"},
              {"kind": "material", "id": "reagent-a", "claimed_status": "available", "quantity": 50, "need_by_day": 10}],
          "time_estimate": {"equipment_days": 4, "labor_days": 6, "waiting_days": 3, "detection_days": 2, "total_days": 11, "start_day": 5},
          "conclusion": "feasible", "conclusion_reason": "all seven categories pass with resources in place"}
    v2_sections = sections_v2()
    v2_items = [
        item("P1", "v2", "hypotheses_variables", "pass", v2_sections["hypotheses_variables"][:40], v2_sections["hypotheses_variables"][:40], "plan section"),
        item("P1", "v2", "controls", "pass", v2_sections["controls"][:40], v2_sections["controls"][:40], "plan section"),
        item("P1", "v2", "equipment_materials", "pass", "5 kit-b units to be procured", "kit-b", "resources.materials[1] lead time 14 days"),
        item("P1", "v2", "time_cost", "pass", "Equipment 4 days, labor 6 days", "Equipment 4 days, labor 6 days", "plan time components"),
        item("P1", "v2", "parameter_ranges", "conditional", "Reaction temperature 300 C proposed", "Reaction temperature 300 C proposed",
             "resources.equipment[0] limits 20-250 C; safety max 200 C",
             conditions=["reduce temperature to <= 200 C or obtain a documented safety waiver"]),
        item("P1", "v2", "risk_anomaly", "missing_info", "", "", "plan section is empty",
             missing_fields=["failure modes", "stop-loss", "fallback"]),
        item("P1", "v2", "ethics_safety", "pass", "Animal work approved under protocol A-2024-01", "A-2024-01", "resources.ethics.animal = approved"),
    ]
    v2 = {"plan_id": "P1", "version": "v2", "items": v2_items,
          "resource_claims": [
              {"kind": "equipment", "id": "oven-01", "claimed_status": "available"},
              {"kind": "material", "id": "kit-b", "claimed_status": "procure", "quantity": 5, "need_by_day": 20,
               "required_action": "place order day 0; confirm arrival day 14"}],
          "time_estimate": {"equipment_days": 4, "labor_days": 6, "waiting_days": 3, "detection_days": 2, "total_days": 11, "start_day": 5},
          "conclusion": "conditional", "conclusion_reason": "parameter over limit and missing risk section hold the plan as conditional"}
    return {"reviews": [v1, v2]}


def final_result(reviews, audit):
    return {"case_id": audit["case_id"], "status": "complete", "reviews": copy.deepcopy(reviews["reviews"]),
            "computed": copy.deepcopy(audit["computed"]), "uncertainty": ["vendor lead times are prospective, not measured"]}


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        case = base_case()
        reviews = base_reviews()
        case_path = work / "case.json"
        write(case_path, case)
        extracted = run(["extract", "--case", str(case_path), "--out", str(work)])
        assert extracted["plan_version_count"] == 2
        inventory = json.loads((work / "inventory.json").read_text(encoding="utf-8"))
        v2_entry = next(entry for entry in inventory["plan_versions"] if entry["version"] == "v2")
        assert v2_entry["empty_sections"] == ["risk_anomaly"]
        passed.append("extract inventories both versions and flags empty sections")

        review_path = work / "review.json"
        write(review_path, reviews)
        inventory_path = work / "inventory.json"
        run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(review_path), "--out", str(work / "blocked.json")], 1)
        passed.append("unverified inventory blocks validation")

        inventory["input_verified"] = True
        write(inventory_path, inventory)
        audit_path = work / "audit.json"
        validated = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(review_path), "--out", str(audit_path)])
        assert validated["status"] == "ok", validated
        assert validated["computed"]["P1@v1"]["derived_conclusion"] == "feasible"
        assert validated["computed"]["P1@v1"]["finish_day"] == 16
        assert validated["computed"]["P1@v2"]["derived_conclusion"] == "conditional"
        assert validated["computed"]["P1@v2"]["material_arrivals"] == {"kit-b": 14}
        passed.append("valid review passes; conclusions derived and lead-time arithmetic recomputed")

        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        result_path = work / "result.json"
        write(result_path, final_result(reviews, audit))
        checked = run(["check", "--case", str(case_path), "--audit", str(audit_path), "--result", str(result_path)])
        assert checked["status"] == "checked", checked
        passed.append("valid delivery passes schema and revalidation gate")

        empty_case = base_case()
        empty_case["plans"] = []
        write(work / "empty-case.json", empty_case)
        rejected = run(["extract", "--case", str(work / "empty-case.json"), "--out", str(work / "empty")], 1)
        assert any("no plan versions" in message for message in rejected["errors"])
        passed.append("empty plan list rejected honestly")

        dropped = copy.deepcopy(reviews)
        dropped["reviews"] = [dropped["reviews"][0]]
        write(work / "dropped.json", dropped)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(work / "dropped.json"), "--out", str(work / "a.json")], 1)
        assert any("missing review for plan version P1@v2" in message for message in rejected["errors"])
        passed.append("every plan version must be reviewed")

        missing_cat = copy.deepcopy(reviews)
        missing_cat["reviews"][0]["items"] = [i for i in missing_cat["reviews"][0]["items"] if i["category"] != "controls"]
        write(work / "missing-cat.json", missing_cat)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(work / "missing-cat.json"), "--out", str(work / "a.json")], 1)
        assert any("category controls has no review item" in message for message in rejected["errors"])
        passed.append("all seven categories required per version")

        fabricated = copy.deepcopy(reviews)
        fabricated["reviews"][0]["items"][0]["locator"]["quote"] = "the plan guarantees 99% yield"
        write(work / "fabricated.json", fabricated)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(work / "fabricated.json"), "--out", str(work / "a.json")], 1)
        assert any("verbatim" in message for message in rejected["errors"])
        passed.append("fabricated plan locator quote rejected")

        silent = copy.deepcopy(reviews)
        risk_item = next(i for i in silent["reviews"][1]["items"] if i["category"] == "risk_anomaly")
        risk_item["verdict"] = "pass"
        risk_item["locator"]["quote"] = "If no signal in two batches"
        risk_item["evidence"] = [{"quote": "If no signal in two batches"}]
        write(work / "silent.json", silent)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(work / "silent.json"), "--out", str(work / "a.json")], 1)
        assert any("cannot be judged pass" in message for message in rejected["errors"])
        no_fields = copy.deepcopy(reviews)
        next(i for i in no_fields["reviews"][1]["items"] if i["category"] == "risk_anomaly")["missing_fields"] = []
        write(work / "no-fields.json", no_fields)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(work / "no-fields.json"), "--out", str(work / "a.json")], 1)
        assert any("not stated' is not 'satisfied" in message for message in rejected["errors"])
        passed.append("'not stated in plan' cannot be treated as satisfied")

        absent = copy.deepcopy(reviews)
        absent["reviews"][0]["resource_claims"][0]["id"] = "gc-ms-99"
        write(work / "absent.json", absent)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(work / "absent.json"), "--out", str(work / "a.json")], 1)
        assert any("not in resource inventory" in message for message in rejected["errors"])
        late_device_case = base_case()
        late_device_case["resources"]["equipment"][0]["available_from_day"] = 10
        write(work / "late-device-case.json", late_device_case)
        rejected = run(["validate", "--case", str(work / "late-device-case.json"), "--inventory", str(inventory_path), "--review", str(review_path), "--out", str(work / "a.json")], 1)
        assert any("available from day 10 after start day 5" in message for message in rejected["errors"])
        passed.append("unavailable/late equipment cannot be claimed available")

        over_stock = copy.deepcopy(reviews)
        over_stock["reviews"][1]["resource_claims"][1] = {"kind": "material", "id": "kit-b", "claimed_status": "available", "quantity": 5, "need_by_day": 20}
        write(work / "over-stock.json", over_stock)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(work / "over-stock.json"), "--out", str(work / "a.json")], 1)
        assert any("exceeds stock" in message for message in rejected["errors"])
        late_order = copy.deepcopy(reviews)
        late_order["reviews"][1]["resource_claims"][1]["need_by_day"] = 5
        write(work / "late-order.json", late_order)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(work / "late-order.json"), "--out", str(work / "a.json")], 1)
        assert any("misses need_by_day 5" in message for message in rejected["errors"])
        passed.append("stock and procurement lead-time arithmetic enforced")

        bad_total = copy.deepcopy(reviews)
        bad_total["reviews"][0]["time_estimate"]["total_days"] = 20
        write(work / "bad-total.json", bad_total)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(work / "bad-total.json"), "--out", str(work / "a.json")], 1)
        assert any("recomputed 11" in message for message in rejected["errors"])
        bad_component = copy.deepcopy(reviews)
        bad_component["reviews"][0]["time_estimate"]["waiting_days"] = 1
        write(work / "bad-component.json", bad_component)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(work / "bad-component.json"), "--out", str(work / "a.json")], 1)
        assert any("estimation must trace to the plan" in message for message in rejected["errors"])
        passed.append("time estimate must trace to plan components and recompute")

        tight_case = base_case()
        tight_case["resources"]["window_end_day"] = 10
        write(work / "tight-case.json", tight_case)
        rejected = run(["validate", "--case", str(work / "tight-case.json"), "--inventory", str(inventory_path), "--review", str(review_path), "--out", str(work / "a.json")], 1)
        assert any("exceeds window end 10" in message for message in rejected["errors"])
        passed.append("schedule window conflict cannot stay feasible")

        pending_case = base_case()
        pending_case["resources"]["ethics"]["animal"] = "pending"
        write(work / "pending-case.json", pending_case)
        rejected = run(["validate", "--case", str(work / "pending-case.json"), "--inventory", str(inventory_path), "--review", str(review_path), "--out", str(work / "a.json")], 1)
        assert any("ethics status 'pending' cannot be judged pass" in message for message in rejected["errors"])
        passed.append("unapproved ethics cannot pass")

        param_pass = copy.deepcopy(reviews)
        param_item = next(i for i in param_pass["reviews"][1]["items"] if i["category"] == "parameter_ranges")
        param_item["verdict"] = "pass"
        param_item["conditions"] = []
        write(work / "param-pass.json", param_pass)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(work / "param-pass.json"), "--out", str(work / "a.json")], 1)
        assert any("exceeds" in message and "parameter_ranges needs" in message for message in rejected["errors"])
        passed.append("over-limit parameter cannot be judged pass")

        wrong_conclusion = copy.deepcopy(reviews)
        wrong_conclusion["reviews"][1]["conclusion"] = "feasible"
        write(work / "wrong-conclusion.json", wrong_conclusion)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(work / "wrong-conclusion.json"), "--out", str(work / "a.json")], 1)
        assert any("!= derived 'conditional'" in message for message in rejected["errors"])
        no_conditions = copy.deepcopy(reviews)
        next(i for i in no_conditions["reviews"][1]["items"] if i["category"] == "parameter_ranges")["conditions"] = []
        write(work / "no-conditions.json", no_conditions)
        rejected = run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(work / "no-conditions.json"), "--out", str(work / "a.json")], 1)
        assert any("concrete conditions" in message for message in rejected["errors"])
        passed.append("conclusion must follow verdicts; conditional needs concrete conditions")

        run(["validate", "--case", str(case_path), "--inventory", str(inventory_path), "--review", str(review_path), "--out", str(work / "audit-again.json")])
        assert hashlib.sha256(audit_path.read_bytes()).hexdigest() == hashlib.sha256((work / "audit-again.json").read_bytes()).hexdigest()
        passed.append("repeat validation byte-identical")

        partial = final_result(reviews, audit)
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
