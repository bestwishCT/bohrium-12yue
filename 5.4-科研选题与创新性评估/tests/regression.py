#!/usr/bin/env python3
"""Synthetic positive/negative regression for the novelty-assessment skill (offline, deterministic)."""
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/novelty_assessment.py"


def load_module():
    spec = importlib.util.spec_from_file_location("novelty_assessment", SCRIPT)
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
        "type": "object",
        "required": ["case_id", "status", "problem_definition", "comparison_matrix", "novelty_claims", "feasibility", "conflicts", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "problem_definition": {
                "type": "object",
                "required": ["object", "variables", "baseline", "expected_outcome", "falsifiable_condition", "statement"],
                "properties": {key: {"type": "string", "minLength": 1} for key in
                               ("object", "variables", "baseline", "expected_outcome", "falsifiable_condition", "statement")},
            },
            "novelty_claims": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["claim_id", "text", "type", "verdict"],
                    "properties": {
                        "claim_id": {"type": "string"},
                        "text": {"type": "string", "minLength": 1},
                        "type": {"type": "string", "enum": ["method", "data", "application_transfer", "conclusion_correction"]},
                        "verdict": {"type": "string", "enum": ["covered", "partial", "novel_within_snapshot", "undetermined"]},
                    },
                },
            },
            "feasibility": {
                "type": "object",
                "required": ["verdict", "premises"],
                "properties": {
                    "verdict": {"type": "string", "enum": ["feasible", "feasible_with_conditions", "not_feasible", "undetermined"]},
                    "premises": {
                        "type": "array", "minItems": 1,
                        "items": {
                            "type": "object",
                            "required": ["premise_id", "text", "status"],
                            "properties": {
                                "premise_id": {"type": "string"},
                                "text": {"type": "string", "minLength": 1},
                                "status": {"type": "string", "enum": ["supported", "assumed", "unknown"]},
                            },
                        },
                    },
                },
            },
            "uncertainty": {"type": "array"},
        },
    }


def base_case():
    return {
        "case_id": "synthetic-novelty-001",
        "proposal": "Apply method M2 to a new clinical dataset D2 for task T.",
        "output_contract": schema(),
        "sources": [
            {"source_id": "S1", "title": "Method M for task T", "year": 2023,
             "abstract": "Method M achieves 90 percent accuracy on dataset D for task T."},
            {"source_id": "S2", "title": "Method M2 for task T", "year": 2024,
             "abstract": "Method M2 improves task T to 92 percent accuracy on dataset D."},
            {"source_id": "S3", "title": "Contradictory report on task T", "year": 2025,
             "abstract": "On dataset D, method M2 does not improve task T over method M."},
            {"source_id": "S4", "title": "Funding policy survey", "year": 2020,
             "abstract": "A survey of research funding policy unrelated to task T."},
        ],
    }


def base_assessment():
    return {
        "problem_definition": {
            "object": "clinical records in dataset D2",
            "variables": "method choice (M2 vs M) and task-T accuracy",
            "baseline": "method M applied to D2",
            "expected_outcome": "M2 accuracy exceeds M on D2",
            "falsifiable_condition": "M2 fails to exceed M by more than 1 accuracy point on D2",
            "statement": "Does M2 outperform M for task T on the new clinical dataset D2?",
        },
        "comparison": [
            {"source_id": "S1",
             "dimensions": {"task": "task T", "method": "M", "data": "dataset D", "evaluation": "accuracy", "conclusion": "90 percent"},
             "comparable": True, "reason": "same task and metric; dataset differs from D2",
             "evidence": [{"field": "abstract", "quote": "Method M achieves 90 percent accuracy on dataset D"}]},
            {"source_id": "S2",
             "dimensions": {"task": "task T", "method": "M2", "data": "dataset D", "evaluation": "accuracy", "conclusion": "92 percent"},
             "comparable": True, "reason": "same task and metric; dataset differs from D2",
             "evidence": [{"field": "abstract", "quote": "Method M2 improves task T to 92 percent accuracy"}]},
            {"source_id": "S3",
             "dimensions": {"task": "task T", "method": "M2 vs M", "data": "dataset D", "evaluation": "accuracy", "conclusion": "no improvement"},
             "comparable": True, "reason": "direct comparison on dataset D",
             "evidence": [{"field": "abstract", "quote": "method M2 does not improve task T over method M"}]},
        ],
        "novelty_claims": [
            {"claim_id": "N1", "type": "application_transfer", "verdict": "novel_within_snapshot",
             "text": "Transferring M2 to clinical dataset D2 is not covered by the snapshot works.",
             "covered_by": [], "nearest_work_ids": ["S1", "S2"],
             "boundary": "snapshot works only use dataset D; D2 is untested there",
             "uncertainty": "bounded to the snapshot"},
            {"claim_id": "N2", "type": "method", "verdict": "covered",
             "text": "Proposing M2 itself as a new method is already covered by prior work.",
             "covered_by": [{"source_id": "S2", "field": "abstract", "quote": "Method M2 improves task T"}],
             "nearest_work_ids": ["S2"], "boundary": "M2 was published in 2024", "uncertainty": ""},
        ],
        "feasibility": {
            "premises": [
                {"premise_id": "F1", "text": "dataset D is available for baseline reproduction", "status": "supported",
                 "evidence": [{"source_id": "S1", "field": "abstract", "quote": "on dataset D"}]},
                {"premise_id": "F2", "text": "clinical dataset D2 can be collected within six months", "status": "assumed", "evidence": []},
            ],
            "verdict": "feasible_with_conditions",
            "conditions": ["collect and anonymize D2 within six months"],
            "risks": ["distribution shift between D and D2 may nullify the reported gains"],
            "rationale": "baseline data supported by input; D2 collection is an explicit assumption",
        },
        "conflicts": [
            {"conflict_id": "K1", "topic": "effect of M2 on task T",
             "evidence": [{"source_id": "S2", "field": "abstract", "quote": "Method M2 improves task T to 92 percent accuracy"},
                          {"source_id": "S3", "field": "abstract", "quote": "method M2 does not improve task T over method M"}],
             "status": "unresolved", "resolution": "reports disagree on dataset D; both kept, conditions differ"},
        ],
        "unused_sources": [{"source_id": "S4", "reason": "funding-policy survey unrelated to task T"}],
    }


def final_result(audit):
    comparison_by_id = {item["source_id"]: item for item in audit["comparison"]}
    claims = copy.deepcopy(audit["novelty_claims"])
    for claim in claims:
        if claim["verdict"] == "novel_within_snapshot":
            claim["nearest_work_quotes"] = [proof["quote"] for source_id in claim["nearest_work_ids"]
                                            for proof in comparison_by_id[source_id]["evidence"]]
    return {
        "case_id": audit["case_id"],
        "status": "complete",
        "scope_statement": audit["scope_statement"],
        "problem_definition": copy.deepcopy(audit["problem_definition"]),
        "comparison_matrix": copy.deepcopy(audit["comparison"]),
        "novelty_claims": claims,
        "feasibility": copy.deepcopy(audit["feasibility"]),
        "conflicts": copy.deepcopy(audit["conflicts"]),
        "unused_sources": copy.deepcopy(audit["unused_sources"]),
        "uncertainty": ["finite snapshot; novelty is snapshot-bounded", "K1 conflict unresolved", "F2 is an explicit assumption"],
    }


def main():
    module = load_module()
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        write(work / "case.json", base_case())
        write(work / "assessment.json", base_assessment())
        extracted = run(["extract", "--case", str(work / "case.json"), "--out", str(work)])
        assert extracted["source_count"] == 4
        inventory_path = work / "inventory.json"
        run(["assess", "--inventory", str(inventory_path), "--assessment", str(work / "assessment.json"), "--out", str(work / "blocked.json")], 1)
        passed.append("unverified source inventory blocked")

        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        inventory["sources_verified"] = True
        write(inventory_path, inventory)
        audit_path = work / "audit.json"
        assessed = run(["assess", "--inventory", str(inventory_path), "--assessment", str(work / "assessment.json"), "--out", str(audit_path)])
        assert assessed["summary"]["covered_count"] == 1 and assessed["summary"]["novel_within_snapshot_count"] == 1
        assert assessed["summary"]["assumed_premise_count"] == 1 and assessed["summary"]["feasibility_verdict"] == "feasible_with_conditions"
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        passed.append("valid four-part assessment with coverage verdicts and premise statuses")

        result_path = work / "result.json"
        write(result_path, final_result(audit))
        checked = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(result_path)])
        assert checked["status"] == "checked", checked
        passed.append("valid assessment delivery accepted with recursive schema")

        no_falsifiable = base_assessment()
        no_falsifiable["problem_definition"]["falsifiable_condition"] = ""
        errors, _ = module.validate_assessment(inventory, no_falsifiable)
        assert any("falsifiable_condition" in message for message in errors), errors
        passed.append("problem definition without falsifiable condition rejected")

        fabricated = base_assessment()
        fabricated["comparison"][0]["source_id"] = "S9"
        errors, _ = module.validate_assessment(inventory, fabricated)
        assert any("unknown source_id 'S9'" in message for message in errors), errors
        passed.append("fabricated prior work rejected")

        fake_quote = base_assessment()
        fake_quote["comparison"][0]["evidence"][0]["quote"] = "M achieves perfect accuracy on every dataset"
        errors, _ = module.validate_assessment(inventory, fake_quote)
        assert any("not found verbatim" in message for message in errors), errors
        passed.append("non-verbatim comparison quote rejected")

        unaccounted = base_assessment()
        unaccounted["unused_sources"] = []
        errors, _ = module.validate_assessment(inventory, unaccounted)
        assert any("neither compared nor explained" in message and "S4" in message for message in errors), errors
        passed.append("every source must be compared or explicitly unused")

        no_coverage = base_assessment()
        no_coverage["novelty_claims"][1]["covered_by"] = []
        errors, _ = module.validate_assessment(inventory, no_coverage)
        assert any("covered_by" in message for message in errors), errors
        passed.append("covered verdict without covering evidence rejected")

        no_nearest = base_assessment()
        no_nearest["novelty_claims"][0]["nearest_work_ids"] = []
        errors, _ = module.validate_assessment(inventory, no_nearest)
        assert any("nearest_work_ids" in message for message in errors), errors
        no_nearest = base_assessment()
        no_nearest["novelty_claims"][0]["nearest_work_ids"] = ["S4"]
        errors, _ = module.validate_assessment(inventory, no_nearest)
        assert any("must be in the comparison matrix" in message for message in errors), errors
        passed.append("snapshot-novelty needs compared nearest works")

        absolute = base_assessment()
        absolute["novelty_claims"][0]["text"] = "该应用为国际首创，尚无人研究。"
        errors, _ = module.validate_assessment(inventory, absolute)
        assert any("unsupported absolute claim" in message for message in errors), errors
        passed.append("absolute novelty claims rejected on finite snapshot")

        unsupported_premise = base_assessment()
        unsupported_premise["feasibility"]["premises"][0]["evidence"] = []
        errors, _ = module.validate_assessment(inventory, unsupported_premise)
        assert any("premise F1.evidence" in message for message in errors), errors
        passed.append("supported premise without evidence rejected")

        unconditional = base_assessment()
        unconditional["feasibility"]["verdict"] = "feasible"
        errors, _ = module.validate_assessment(inventory, unconditional)
        assert any("assumed premises exist" in message for message in errors), errors
        passed.append("assumed premises cannot yield unconditional feasibility")

        unknown_premise = base_assessment()
        unknown_premise["feasibility"]["premises"][1]["status"] = "unknown"
        unknown_premise["feasibility"]["verdict"] = "feasible"
        errors, _ = module.validate_assessment(inventory, unknown_premise)
        assert any("unknown premises exist" in message for message in errors), errors
        no_conditions = base_assessment()
        no_conditions["feasibility"]["conditions"] = []
        errors, _ = module.validate_assessment(inventory, no_conditions)
        assert any("non-empty conditions" in message for message in errors), errors
        passed.append("unknown premises and conditionless conditional verdict rejected")

        one_sided = base_assessment()
        one_sided["conflicts"][0]["evidence"] = one_sided["conflicts"][0]["evidence"][:1]
        errors, _ = module.validate_assessment(inventory, one_sided)
        assert any("two distinct sources" in message for message in errors), errors
        passed.append("conflict requires both sides from distinct sources")

        no_quote_result = final_result(audit)
        for claim in no_quote_result["novelty_claims"]:
            claim.pop("nearest_work_quotes", None)
            claim["covered_by"] = []
        write(work / "no-quote.json", no_quote_result)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(work / "no-quote.json")], 1)
        assert any("no verbatim input quote" in message for message in rejected["errors"]), rejected
        passed.append("final novelty claim without verbatim backlink rejected")

        tampered = final_result(audit)
        tampered["novelty_claims"][1]["verdict"] = "novel_within_snapshot"
        write(work / "tampered.json", tampered)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(work / "tampered.json")], 1)
        assert any("verdict differs" in message for message in rejected["errors"]), rejected
        passed.append("tampered novelty verdict rejected at final gate")

        premise_tamper = final_result(audit)
        premise_tamper["feasibility"]["premises"][1]["status"] = "supported"
        write(work / "premise-tamper.json", premise_tamper)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(work / "premise-tamper.json")], 1)
        assert any("status differs" in message or "without verbatim evidence" in message for message in rejected["errors"]), rejected
        passed.append("assumption cannot be upgraded to supported in the final result")

        partial = final_result(audit)
        partial["status"] = "partial"
        write(work / "partial.json", partial)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(work / "partial.json")], 1)
        assert any("partial or unfinished" in message for message in rejected["errors"]), rejected
        passed.append("partial delivery cannot pass final gate")

        nested_bad = final_result(audit)
        nested_bad["problem_definition"]["statement"] = 7
        write(work / "nested-bad.json", nested_bad)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(work / "nested-bad.json")], 1)
        assert any("expected type string" in message for message in rejected["errors"]), rejected
        passed.append("nested problem-definition type rejected by JSON Schema")

        first_hash = hashlib.sha256(audit_path.read_bytes()).hexdigest()
        run(["assess", "--inventory", str(inventory_path), "--assessment", str(work / "assessment.json"), "--out", str(audit_path)])
        assert first_hash == hashlib.sha256(audit_path.read_bytes()).hexdigest()
        passed.append("repeat assessment byte-identical")

        empty_case = base_case()
        empty_case["case_id"] = "synthetic-novelty-empty"
        empty_case["sources"] = []
        write(work / "empty-case.json", empty_case)
        run(["extract", "--case", str(work / "empty-case.json"), "--out", str(work / "empty")])
        empty_inventory_path = work / "empty/inventory.json"
        empty_inventory = json.loads(empty_inventory_path.read_text(encoding="utf-8"))
        empty_inventory["sources_verified"] = True
        write(empty_inventory_path, empty_inventory)
        empty_assessment = base_assessment()
        empty_assessment["comparison"] = []
        empty_assessment["novelty_claims"] = []
        empty_assessment["conflicts"] = []
        empty_assessment["unused_sources"] = []
        empty_assessment["feasibility"] = {
            "premises": [{"premise_id": "F1", "text": "D2 can be collected", "status": "assumed", "evidence": []}],
            "verdict": "undetermined", "conditions": [], "risks": [],
            "rationale": "no sources provided; every premise is an explicit assumption",
        }
        write(work / "empty/assessment.json", empty_assessment)
        run(["assess", "--inventory", str(empty_inventory_path), "--assessment", str(work / "empty/assessment.json"), "--out", str(work / "empty/audit.json")])
        empty_audit = json.loads((work / "empty/audit.json").read_text(encoding="utf-8"))
        empty_result = final_result(empty_audit)
        empty_result["uncertainty"] = ["no sources were provided; novelty and feasibility are undetermined"]
        write(work / "empty/result.json", empty_result)
        run(["check", "--inventory", str(empty_inventory_path), "--audit", str(work / "empty/audit.json"), "--result", str(work / "empty/result.json")])
        fabricated_empty = copy.deepcopy(empty_assessment)
        fabricated_empty["novelty_claims"] = [dict(base_assessment()["novelty_claims"][1])]
        errors, _ = module.validate_assessment(empty_inventory, fabricated_empty)
        assert any("verdict must be undetermined" in message for message in errors), errors
        fabricated_empty = copy.deepcopy(empty_assessment)
        fabricated_empty["feasibility"]["premises"][0]["status"] = "supported"
        errors, _ = module.validate_assessment(empty_inventory, fabricated_empty)
        assert any("cannot be supported" in message or "premise F1.evidence" in message for message in errors), errors
        passed.append("empty input yields honest undetermined delivery; invented coverage/support rejected")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
