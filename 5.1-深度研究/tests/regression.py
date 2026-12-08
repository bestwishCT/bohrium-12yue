#!/usr/bin/env python3
"""Synthetic positive/negative regression for the deep-research skill (offline, deterministic)."""
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/deep_research.py"


def load_module():
    spec = importlib.util.spec_from_file_location("deep_research", SCRIPT)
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
        "required": ["case_id", "status", "subquestions", "search_plan", "evidence", "conclusions", "conflicts", "gaps", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "evidence": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["evidence_id", "source_id", "field", "quote"],
                    "properties": {
                        "evidence_id": {"type": "string"},
                        "source_id": {"type": "string"},
                        "field": {"type": "string", "minLength": 1},
                        "quote": {"type": "string", "minLength": 1},
                    },
                },
            },
            "conclusions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["conclusion_id", "text", "kind", "evidence_refs"],
                    "properties": {
                        "conclusion_id": {"type": "string"},
                        "text": {"type": "string", "minLength": 1},
                        "kind": {"type": "string", "enum": ["fact", "inference", "undetermined"]},
                        "evidence_refs": {"type": "array", "minItems": 1, "items": {"type": "string"}},
                    },
                },
            },
            "uncertainty": {"type": "array"},
        },
    }


def base_case():
    return {
        "case_id": "synthetic-deep-001",
        "research_question": "In adults with condition Z, does intervention X improve outcome Y versus placebo, and what remains unresolved?",
        "output_contract": schema(),
        "sources": [
            {"source_id": "S1", "title": "Randomized trial of intervention X in condition Z",
             "abstract": "In adults with condition Z, intervention X improved outcome Y versus placebo at 12 weeks.", "year": 2024},
            {"source_id": "S2", "title": "Cohort study of intervention X and outcome Y",
             "abstract": "In this cohort of adults with condition Z, intervention X showed no improvement in outcome Y at 12 weeks.", "year": 2025},
            {"source_id": "S3", "title": "Laboratory methods for intervention X",
             "abstract": "We describe an assay protocol for measuring intervention X activity in vitro.", "year": 2022},
            {"source_id": "S4", "title": "Background review of condition Z",
             "abstract": "Long-term effects of intervention X beyond one year remain uncharacterized in condition Z.", "year": 2023},
            {"source_id": "S5", "title": "Unrelated editorial on research funding",
             "abstract": "This editorial discusses funding policy and does not study condition Z.", "year": 2021},
        ],
    }


def base_analysis():
    return {
        "subquestions": [
            {"id": "Q1", "question": "Does X improve Y at 12 weeks in adults with Z?", "aspect": "effect", "depends_on": [], "rationale": "core efficacy comparison"},
            {"id": "Q2", "question": "Are effects durable beyond one year?", "aspect": "durability", "depends_on": ["Q1"], "rationale": "durability only matters if short-term effect exists"},
            {"id": "Q3", "question": "Which assay measures X activity?", "aspect": "method", "depends_on": [], "rationale": "measurement precondition"},
        ],
        "search_plan": [
            {"step_id": "P1", "subquestion_id": "Q1", "query": "intervention X AND condition Z AND outcome Y", "sources_scope": ["input snapshot"],
             "order": 1, "stop_condition": "stop when snapshot sources are exhausted", "status": "executed", "tool_call_ids": ["T1"], "returned_source_ids": ["S1", "S2"]},
            {"step_id": "P2", "subquestion_id": "Q2", "query": "intervention X long-term follow-up condition Z", "sources_scope": ["input snapshot"],
             "order": 2, "stop_condition": "stop after one full snapshot pass", "status": "executed", "tool_call_ids": ["T2"], "returned_source_ids": []},
            {"step_id": "P3", "subquestion_id": "Q3", "query": "intervention X assay protocol", "sources_scope": ["input snapshot"],
             "order": 3, "stop_condition": "stop at first validated protocol", "status": "executed", "tool_call_ids": ["T3"], "returned_source_ids": ["S3"]},
            {"step_id": "P4", "subquestion_id": "Q2", "query": "condition Z background review", "sources_scope": ["input snapshot"],
             "order": 4, "stop_condition": "stop at first review", "status": "executed", "tool_call_ids": ["T5"], "returned_source_ids": ["S4"]},
            {"step_id": "P5", "subquestion_id": "Q1", "query": "condition Z guideline", "sources_scope": ["external registry (not available offline)"],
             "order": 5, "stop_condition": "run only if P1 conflict stays unresolved and access is granted", "status": "provided_not_executed", "tool_call_ids": [], "returned_source_ids": []},
        ],
        "tool_calls": [
            {"call_id": "T1", "tool": "snapshot_search", "parameters": {"query": "intervention X AND condition Z AND outcome Y"}, "status": "ok",
             "result_summary": "2 sources matched", "returned_source_ids": ["S1", "S2"], "error": "", "retry_of": None},
            {"call_id": "T2", "tool": "snapshot_search", "parameters": {"query": "intervention X long-term follow-up condition Z"}, "status": "ok",
             "result_summary": "0 sources matched", "returned_source_ids": [], "error": "", "retry_of": None},
            {"call_id": "T3", "tool": "snapshot_search", "parameters": {"query": "intervention X assay protocol"}, "status": "ok",
             "result_summary": "1 source matched", "returned_source_ids": ["S3"], "error": "", "retry_of": None},
            {"call_id": "T4", "tool": "pdf_parse", "parameters": {"file": "S4.pdf"}, "status": "failed",
             "result_summary": "", "returned_source_ids": [], "error": "parser timeout on first attempt", "retry_of": None},
            {"call_id": "T5", "tool": "pdf_parse", "parameters": {"file": "S4.pdf", "attempt": 2}, "status": "ok",
             "result_summary": "abstract text recovered", "returned_source_ids": ["S4"], "error": "", "retry_of": "T4"},
        ],
        "evidence": [
            {"evidence_id": "E1", "source_id": "S1", "field": "abstract", "quote": "intervention X improved outcome Y versus placebo at 12 weeks", "subquestion_ids": ["Q1"], "note": "RCT positive"},
            {"evidence_id": "E2", "source_id": "S2", "field": "abstract", "quote": "intervention X showed no improvement in outcome Y at 12 weeks", "subquestion_ids": ["Q1"], "note": "cohort null"},
            {"evidence_id": "E3", "source_id": "S4", "field": "abstract", "quote": "Long-term effects of intervention X beyond one year remain uncharacterized", "subquestion_ids": ["Q2"], "note": "open durability"},
            {"evidence_id": "E4", "source_id": "S3", "field": "abstract", "quote": "assay protocol for measuring intervention X activity in vitro", "subquestion_ids": ["Q3"], "note": "method available"},
        ],
        "conclusions": [
            {"conclusion_id": "C1", "subquestion_ids": ["Q1"], "kind": "fact",
             "text": "Within the snapshot, the randomized trial reports improvement at 12 weeks while the cohort reports none.",
             "evidence_refs": ["E1", "E2"], "confidence": 0.9, "uncertainty": ""},
            {"conclusion_id": "C2", "subquestion_ids": ["Q2"], "kind": "undetermined",
             "text": "Durability beyond one year cannot be determined from the snapshot.",
             "evidence_refs": ["E3"], "confidence": 0.4, "uncertainty": "no long-term follow-up data in input"},
            {"conclusion_id": "C3", "subquestion_ids": ["Q3"], "kind": "fact",
             "text": "An in vitro assay protocol for intervention X is available in the snapshot.",
             "evidence_refs": ["E4"], "confidence": 0.8, "uncertainty": ""},
        ],
        "conflicts": [
            {"conflict_id": "K1", "topic": "12-week efficacy of X on Y", "evidence_refs": ["E1", "E2"], "status": "unresolved",
             "resolution": "RCT and cohort differ in design; both results are reported side by side instead of picking one."},
        ],
        "gaps": [
            {"gap_id": "G1", "text": "No long-term follow-up study was returned by the recorded snapshot search.", "type": "search_gap",
             "search_step_ids": ["P2"], "evidence_refs": [], "scope_note": "limited to snapshot search P2; not a claim about the whole field"},
            {"gap_id": "G2", "text": "Long-term effects remain uncharacterized according to the background review.", "type": "evidence_gap",
             "search_step_ids": [], "evidence_refs": ["E3"], "scope_note": "as stated by S4 within the snapshot"},
        ],
        "unused_sources": [{"source_id": "S5", "reason": "funding-policy editorial, unrelated to condition Z or intervention X"}],
        "uncovered_subquestions": [],
    }


def final_result(audit):
    evidence_by_id = {item["evidence_id"]: item for item in audit["evidence"]}
    conclusions = copy.deepcopy(audit["conclusions"])
    for conclusion in conclusions:
        conclusion["evidence_quotes"] = [evidence_by_id[ref]["quote"] for ref in conclusion["evidence_refs"]]
    return {
        "case_id": audit["case_id"],
        "status": "complete",
        "scope_statement": audit["scope_statement"],
        "subquestions": copy.deepcopy(audit["subquestions"]),
        "search_plan": copy.deepcopy(audit["search_plan"]),
        "tool_calls": copy.deepcopy(audit["tool_calls"]),
        "evidence": copy.deepcopy(audit["evidence"]),
        "conclusions": conclusions,
        "conflicts": copy.deepcopy(audit["conflicts"]),
        "gaps": copy.deepcopy(audit["gaps"]),
        "unused_sources": copy.deepcopy(audit["unused_sources"]),
        "uncertainty": ["finite snapshot; no global recall claimed", "K1 remains unresolved"],
    }


def main():
    module = load_module()
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        case_path = work / "case.json"
        write(case_path, base_case())
        analysis_path = work / "analysis.json"
        write(analysis_path, base_analysis())
        extracted = run(["extract", "--case", str(case_path), "--out", str(work)])
        assert extracted["status"] == "extracted" and extracted["source_count"] == 5
        inventory_path = work / "inventory.json"
        run(["assemble", "--inventory", str(inventory_path), "--analysis", str(analysis_path), "--out", str(work / "blocked.json")], 1)
        passed.append("unverified source inventory blocked")

        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        inventory["sources_verified"] = True
        write(inventory_path, inventory)
        audit_path = work / "audit.json"
        assembled = run(["assemble", "--inventory", str(inventory_path), "--analysis", str(analysis_path), "--out", str(audit_path)])
        assert assembled["summary"]["conclusion_count"] == 3 and assembled["summary"]["executed_search_count"] == 4
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        assert all(audit["coverage"].values()), audit["coverage"]
        passed.append("valid decomposition/plan/trace/synthesis assembly with six-aspect coverage")

        result_path = work / "result.json"
        write(result_path, final_result(audit))
        checked = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(result_path)])
        assert checked["status"] == "checked", checked
        passed.append("valid recursive-schema delivery accepted")

        empty_conclusions = final_result(audit)
        empty_conclusions["conclusions"] = []
        write(work / "empty-conclusions.json", empty_conclusions)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(work / "empty-conclusions.json")], 1)
        assert any("conclusions ids differ" in message for message in rejected["errors"]), rejected
        passed.append("dropped conclusions rejected at final gate")

        fabricated = base_analysis()
        fabricated["evidence"][0]["source_id"] = "S9"
        errors, _ = module.validate_analysis(inventory, fabricated)
        assert any("unknown source_id 'S9'" in message for message in errors), errors
        passed.append("fabricated source rejected")

        fake_quote = base_analysis()
        fake_quote["evidence"][0]["quote"] = "intervention X cured every patient permanently"
        errors, _ = module.validate_analysis(inventory, fake_quote)
        assert any("not found verbatim" in message for message in errors), errors
        passed.append("non-verbatim quote rejected")

        missing_coverage = base_analysis()
        missing_coverage["conclusions"] = missing_coverage["conclusions"][:2]
        errors, _ = module.validate_analysis(inventory, missing_coverage)
        assert any("without a conclusion" in message and "Q3" in message for message in errors), errors
        missing_coverage["uncovered_subquestions"] = [{"id": "Q3", "reason": "budget exhausted before method review"}]
        errors, _ = module.validate_analysis(inventory, missing_coverage)
        assert not errors, errors
        passed.append("subquestion coverage enforced; explicit uncovered reason accepted")

        cyclic = base_analysis()
        cyclic["subquestions"][0]["depends_on"] = ["Q2"]
        errors, _ = module.validate_analysis(inventory, cyclic)
        assert any("cycle" in message for message in errors), errors
        passed.append("dependency cycle rejected")

        bad_step = base_analysis()
        bad_step["search_plan"][0]["tool_call_ids"] = []
        errors, _ = module.validate_analysis(inventory, bad_step)
        assert any("executed step must reference" in message for message in errors), errors
        bad_step = base_analysis()
        bad_step["search_plan"][4]["returned_source_ids"] = ["S1"]
        errors, _ = module.validate_analysis(inventory, bad_step)
        assert any("must not claim tool calls or returned sources" in message for message in errors), errors
        passed.append("executed steps need real traces; not-executed steps cannot claim returns")

        bad_call = base_analysis()
        bad_call["tool_calls"][3]["error"] = ""
        errors, _ = module.validate_analysis(inventory, bad_call)
        assert any("T4.error" in message for message in errors), errors
        passed.append("failed tool call without recorded error rejected")

        no_refs = base_analysis()
        no_refs["conclusions"][0]["evidence_refs"] = []
        errors, _ = module.validate_analysis(inventory, no_refs)
        assert any("evidence_ref back to input" in message for message in errors), errors
        passed.append("conclusion without evidence backlink rejected")

        absolute = base_analysis()
        absolute["conclusions"][0]["text"] = "该方向尚无人研究，本结论覆盖全部文献。"
        errors, _ = module.validate_analysis(inventory, absolute)
        assert any("unsupported absolute claim" in message for message in errors), errors
        passed.append("absolute completeness/novelty claims rejected on finite snapshot")

        bad_gap = base_analysis()
        bad_gap["gaps"][0]["search_step_ids"] = ["P1"]
        errors, _ = module.validate_analysis(inventory, bad_gap)
        assert any("zero returned sources" in message for message in errors), errors
        bad_gap = base_analysis()
        bad_gap["gaps"][1]["text"] = "长期效应无人研究，属于国际首创空白。"
        errors, _ = module.validate_analysis(inventory, bad_gap)
        assert any("unsupported absolute claim" in message for message in errors), errors
        passed.append("gap must cite an empty executed search or evidence; absence-by-search-miss rejected")

        one_sided = base_analysis()
        one_sided["conflicts"][0]["evidence_refs"] = ["E1"]
        errors, _ = module.validate_analysis(inventory, one_sided)
        assert any("two distinct sources" in message for message in errors), errors
        passed.append("conflict requires both sides from distinct sources")

        bad_confidence = base_analysis()
        bad_confidence["conclusions"][0]["confidence"] = 1.5
        errors, _ = module.validate_analysis(inventory, bad_confidence)
        assert any("confidence must be a number in 0..1" in message for message in errors), errors
        passed.append("out-of-range confidence rejected")

        unaccounted = base_analysis()
        unaccounted["unused_sources"] = []
        errors, _ = module.validate_analysis(inventory, unaccounted)
        assert any("neither used as evidence nor explained" in message and "S5" in message for message in errors), errors
        passed.append("every source must be used or explicitly unused with reason")

        no_quote_result = final_result(audit)
        for conclusion in no_quote_result["conclusions"]:
            conclusion.pop("evidence_quotes")
        write(work / "no-quote.json", no_quote_result)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(work / "no-quote.json")], 1)
        assert any("no verbatim input quote" in message for message in rejected["errors"]), rejected
        passed.append("final conclusion without verbatim backlink rejected")

        nested_bad = final_result(audit)
        nested_bad["evidence"][0]["quote"] = 7
        write(work / "nested-bad.json", nested_bad)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(work / "nested-bad.json")], 1)
        assert any("expected type string" in message for message in rejected["errors"]), rejected
        passed.append("nested evidence type rejected by JSON Schema")

        partial = final_result(audit)
        partial["status"] = "partial"
        write(work / "partial.json", partial)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(work / "partial.json")], 1)
        assert any("partial or unfinished" in message for message in rejected["errors"]), rejected
        passed.append("partial delivery cannot pass final gate")

        first_hash = hashlib.sha256(audit_path.read_bytes()).hexdigest()
        run(["assemble", "--inventory", str(inventory_path), "--analysis", str(analysis_path), "--out", str(audit_path)])
        assert first_hash == hashlib.sha256(audit_path.read_bytes()).hexdigest()
        passed.append("repeat assembly byte-identical")

        empty_case = base_case()
        empty_case["case_id"] = "synthetic-deep-empty"
        empty_case["sources"] = []
        write(work / "empty-case.json", empty_case)
        run(["extract", "--case", str(work / "empty-case.json"), "--out", str(work / "empty")])
        empty_inventory_path = work / "empty/inventory.json"
        empty_inventory = json.loads(empty_inventory_path.read_text(encoding="utf-8"))
        empty_inventory["sources_verified"] = True
        write(empty_inventory_path, empty_inventory)
        empty_analysis = {key: [] for key in base_analysis()}
        write(work / "empty/analysis.json", empty_analysis)
        run(["assemble", "--inventory", str(empty_inventory_path), "--analysis", str(work / "empty/analysis.json"), "--out", str(work / "empty/audit.json")])
        empty_audit = json.loads((work / "empty/audit.json").read_text(encoding="utf-8"))
        empty_result = final_result(empty_audit)
        empty_result["uncertainty"] = ["no sources were provided; nothing can be concluded"]
        write(work / "empty/result.json", empty_result)
        run(["check", "--inventory", str(empty_inventory_path), "--audit", str(work / "empty/audit.json"), "--result", str(work / "empty/result.json")])
        fabricated_empty = {key: [] for key in base_analysis()}
        fabricated_empty["conclusions"] = [dict(base_analysis()["conclusions"][0])]
        errors, _ = module.validate_analysis(empty_inventory, fabricated_empty)
        assert any("empty input cannot have conclusions" in message for message in errors), errors
        passed.append("empty input yields honest empty delivery; invented findings rejected")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
