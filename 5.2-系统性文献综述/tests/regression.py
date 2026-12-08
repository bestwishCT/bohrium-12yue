#!/usr/bin/env python3
"""Synthetic positive/negative regression for the systematic-review skill (offline, deterministic)."""
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/systematic_review.py"


def load_module():
    spec = importlib.util.spec_from_file_location("systematic_review", SCRIPT)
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
        "required": ["case_id", "status", "flow", "screening_records", "included_records", "quality_assessments", "claims", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "flow": {
                "type": "object",
                "required": ["identified", "round1_excluded", "round2_excluded", "pending", "included"],
                "properties": {key: {"type": "integer", "minimum": 0} for key in ("identified", "round1_excluded", "round2_excluded", "pending", "included")},
            },
            "claims": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["claim_id", "text", "kind", "evidence"],
                    "properties": {
                        "claim_id": {"type": "string"},
                        "text": {"type": "string", "minLength": 1},
                        "kind": {"type": "string", "enum": ["finding", "conflict", "gap"]},
                        "evidence": {
                            "type": "array", "minItems": 1,
                            "items": {
                                "type": "object",
                                "required": ["source_id", "field", "quote"],
                                "properties": {"source_id": {"type": "string"}, "field": {"type": "string"}, "quote": {"type": "string", "minLength": 1}},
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
        "case_id": "synthetic-review-001",
        "research_question": "Does intervention X improve outcome Y in adults with condition Z?",
        "output_contract": schema(),
        "sources": [
            {"source_id": "S1", "title": "RCT of X in Z (database 1)",
             "abstract": "Randomized trial in adults with condition Z: intervention X improved outcome Y versus placebo at 12 weeks. Randomization and allocation concealment are described.", "year": 2024},
            {"source_id": "S2", "title": "RCT of X in Z (second trial)",
             "abstract": "Randomized trial in adults with condition Z: intervention X showed no improvement in outcome Y at 12 weeks. Randomization is described.", "year": 2025},
            {"source_id": "S3", "title": "X in pediatric condition Q",
             "abstract": "We studied children with condition Q and measured growth.", "year": 2023},
            {"source_id": "S4", "title": "Observational evidence for X and Y",
             "abstract": "An observational cohort of adults with condition Z reporting outcome Y under intervention X.", "year": 2022},
            {"source_id": "S5", "title": "RCT of X in Z, full text restricted",
             "abstract": "Randomized trial of intervention X in adults with condition Z; outcome Y reported only in the unavailable full text.", "year": 2025},
            {"source_id": "S6", "title": "RCT of X in Z (database 1)",
             "abstract": "Randomized trial in adults with condition Z: intervention X improved outcome Y versus placebo at 12 weeks. Duplicate export from a second database.", "year": 2024},
        ],
    }


def base_protocol():
    return {
        "research_question": "Does intervention X improve outcome Y in adults with condition Z?",
        "version": "1.0",
        "conflict_rule": "When include and exclude clauses both match, the clause with the smaller priority number wins; unresolved applicability goes to pending.",
        "searches": [
            {"database": "PubMed (provided snapshot)", "fields": "title/abstract", "query": "intervention X AND condition Z AND outcome Y",
             "date_range": "2015-2026", "language_limits": "en;zh", "intent": "find randomized efficacy evidence", "executed": True, "search_date": "2026-12-01"},
            {"database": "Embase (not available offline)", "fields": "title/abstract", "query": "intervention X AND condition Z",
             "date_range": "2015-2026", "language_limits": "none", "intent": "coverage cross-check", "executed": False, "search_date": ""},
        ],
        "criteria": [
            {"clause_id": "E1", "type": "exclude", "rule": "Population other than adults with condition Z", "priority": 1},
            {"clause_id": "I1", "type": "include", "rule": "Randomized trial in adults with condition Z reporting outcome Y", "priority": 2},
            {"clause_id": "E2", "type": "exclude", "rule": "Non-randomized design", "priority": 3},
            {"clause_id": "E3", "type": "exclude", "rule": "Duplicate export of an already screened record", "priority": 4},
        ],
        "quality_scale": {
            "dimensions": [
                {"name": "design", "anchor_low": "no randomization described", "anchor_high": "randomization and allocation concealment described"},
                {"name": "reporting", "anchor_low": "outcome undefined", "anchor_high": "outcome and timepoint fully specified"},
                {"name": "relevance", "anchor_low": "indirect population", "anchor_high": "exact population and outcome"},
            ],
            "score_min": 0,
            "score_max": 3,
        },
    }


def base_screening():
    return [
        {"source_id": "S1",
         "round1": {"decision": "include", "reason": "adults with Z, randomized, outcome Y in abstract"},
         "round2": {"decision": "include", "clause_id": "I1", "fulltext_available": True, "field": "abstract",
                    "quote": "intervention X improved outcome Y versus placebo at 12 weeks", "reason": "meets I1 on full text"}},
        {"source_id": "S2",
         "round1": {"decision": "include", "reason": "adults with Z, randomized, outcome Y in abstract"},
         "round2": {"decision": "include", "clause_id": "I1", "fulltext_available": True, "field": "abstract",
                    "quote": "intervention X showed no improvement in outcome Y at 12 weeks", "reason": "meets I1; null result still includable"}},
        {"source_id": "S3",
         "round1": {"decision": "exclude", "clause_id": "E1", "field": "abstract", "quote": "children with condition Q", "reason": "wrong population per E1"},
         "round2": {"decision": "not_applicable"}},
        {"source_id": "S4",
         "round1": {"decision": "include", "reason": "adults with Z and outcome Y mentioned"},
         "round2": {"decision": "exclude", "clause_id": "E2", "fulltext_available": True, "field": "abstract",
                    "quote": "observational cohort", "reason": "non-randomized design per E2"}},
        {"source_id": "S5",
         "round1": {"decision": "include", "reason": "adults with Z, randomized"},
         "round2": {"decision": "pending", "fulltext_available": False, "reason": "cannot confirm outcome reporting",
                    "gap": "full text not provided in the snapshot; request access before final decision"}},
        {"source_id": "S6",
         "round1": {"decision": "exclude", "clause_id": "E3", "field": "abstract", "quote": "Duplicate export from a second database", "reason": "duplicate of S1 per E3"},
         "round2": {"decision": "not_applicable"}},
    ]


def base_quality():
    return [
        {"source_id": "S1", "scores": {"design": 3, "reporting": 3, "relevance": 3},
         "evidence": [{"field": "abstract", "quote": "Randomization and allocation concealment are described."}],
         "grade": "high", "note": "high quality: the positive finding carries full weight"},
        {"source_id": "S2", "scores": {"design": 2, "reporting": 2, "relevance": 3},
         "evidence": [{"field": "abstract", "quote": "Randomization is described."}],
         "grade": "moderate", "note": "moderate quality: null finding reported with allocation detail missing"},
    ]


def base_synthesis():
    return {
        "claims": [
            {"claim_id": "F1", "kind": "finding", "text": "One included randomized trial reports improvement in outcome Y at 12 weeks.",
             "evidence": [{"source_id": "S1", "field": "abstract", "quote": "intervention X improved outcome Y versus placebo at 12 weeks"}],
             "quality_note": "supported by a high-quality trial", "uncertainty": ""},
            {"claim_id": "K1", "kind": "conflict", "text": "The two included randomized trials disagree on 12-week efficacy.",
             "evidence": [{"source_id": "S1", "field": "abstract", "quote": "intervention X improved outcome Y versus placebo at 12 weeks"},
                          {"source_id": "S2", "field": "abstract", "quote": "intervention X showed no improvement in outcome Y at 12 weeks"}],
             "quality_note": "high vs moderate quality; both reported", "uncertainty": "design differences unresolved within the snapshot"},
            {"claim_id": "G1", "kind": "gap", "text": "No included trial reports follow-up beyond 12 weeks.",
             "evidence": [{"source_id": "S1", "field": "abstract", "quote": "at 12 weeks"}],
             "search_scope": "snapshot searches over 2015-2026 title/abstract; both included trials report 12 weeks only",
             "quality_note": "", "uncertainty": "snapshot-bounded; not a claim about the whole field"},
        ],
        "flow": {"identified": 6, "round1_excluded": 2, "round2_excluded": 1, "pending": 1, "included": 2},
        "scope_statement": "有限快照综述，仅覆盖已记录检索；不声称全局召回。",
    }


def final_result(screening_audit, quality_audit, review_audit):
    return {
        "case_id": review_audit["case_id"],
        "status": "complete",
        "protocol_version": review_audit["protocol_version"],
        "protocol_hash": review_audit["protocol_hash"],
        "flow": copy.deepcopy(review_audit["flow"]),
        "screening_records": copy.deepcopy(screening_audit["screening_records"]),
        "included_records": list(review_audit["included_ids"]),
        "pending_records": list(review_audit["pending_ids"]),
        "excluded_records": copy.deepcopy(review_audit["excluded"]),
        "quality_assessments": copy.deepcopy(quality_audit["assessments"]),
        "claims": copy.deepcopy(review_audit["claims"]),
        "scope_statement": review_audit["scope_statement"],
        "uncertainty": ["S5 pending: full text unavailable", "K1 conflict unresolved", "finite snapshot; no global recall"],
    }


def main():
    module = load_module()
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        write(work / "case.json", base_case())
        write(work / "protocol.json", base_protocol())
        write(work / "screening.json", base_screening())
        write(work / "quality.json", base_quality())
        write(work / "synthesis.json", base_synthesis())
        extracted = run(["extract", "--case", str(work / "case.json"), "--out", str(work)])
        assert extracted["source_count"] == 6
        inventory_path = work / "inventory.json"
        run(["screen", "--inventory", str(inventory_path), "--protocol", str(work / "protocol.json"),
             "--screening", str(work / "screening.json"), "--out", str(work / "blocked.json")], 1)
        passed.append("unverified source inventory blocked")

        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        inventory["sources_verified"] = True
        write(inventory_path, inventory)
        screening_path = work / "screening-audit.json"
        screened = run(["screen", "--inventory", str(inventory_path), "--protocol", str(work / "protocol.json"),
                        "--screening", str(work / "screening.json"), "--out", str(screening_path)])
        assert screened["flow"] == {"identified": 6, "round1_excluded": 2, "round2_excluded": 1, "pending": 1, "included": 2}
        assert screened["included_ids"] == ["S1", "S2"]
        screening_audit = json.loads(screening_path.read_text(encoding="utf-8"))
        passed.append("two-round screening with clause-bound exclusions and PRISMA-style counts")

        quality_path = work / "quality-audit.json"
        run(["quality", "--inventory", str(inventory_path), "--protocol", str(work / "protocol.json"),
             "--screening", str(screening_path), "--quality", str(work / "quality.json"), "--out", str(quality_path)])
        review_path = work / "review-audit.json"
        run(["synthesize", "--inventory", str(inventory_path), "--screening", str(screening_path),
             "--quality", str(quality_path), "--synthesis", str(work / "synthesis.json"), "--out", str(review_path)])
        review_audit = json.loads(review_path.read_text(encoding="utf-8"))
        quality_audit = json.loads(quality_path.read_text(encoding="utf-8"))
        result_path = work / "result.json"
        write(result_path, final_result(screening_audit, quality_audit, review_audit))
        checked = run(["check", "--inventory", str(inventory_path), "--screening", str(screening_path),
                       "--quality", str(quality_path), "--review", str(review_path), "--result", str(result_path)])
        assert checked["status"] == "checked", checked
        passed.append("full pipeline delivery accepted with recursive schema")

        changed_protocol = base_protocol()
        changed_protocol["criteria"][1]["rule"] = "Any study mentioning outcome Y"
        changed_protocol["version"] = "1.1-sneaky"
        write(work / "changed-protocol.json", changed_protocol)
        rejected = run(["quality", "--inventory", str(inventory_path), "--protocol", str(work / "changed-protocol.json"),
                        "--screening", str(screening_path), "--quality", str(work / "quality.json"), "--out", str(work / "q2.json")], 1)
        assert any("protocol changed after screening" in message for message in rejected["errors"]), rejected
        passed.append("mid-flow protocol relaxation rejected by frozen hash")

        inventory_obj = inventory
        protocol = base_protocol()
        protocol_errors, info = module.validate_protocol(protocol)
        assert not protocol_errors, protocol_errors

        missing_record = base_screening()[:5]
        errors, _ = module.validate_screening(inventory_obj, protocol, info, missing_record)
        assert any("missing screening decisions" in message and "S6" in message for message in errors), errors
        passed.append("screening must cover every source")

        no_clause = base_screening()
        no_clause[2]["round1"]["clause_id"] = "I1"
        errors, _ = module.validate_screening(inventory_obj, protocol, info, no_clause)
        assert any("must cite an exclude clause_id" in message for message in errors), errors
        no_clause = base_screening()
        no_clause[2]["round1"]["clause_id"] = ""
        errors, _ = module.validate_screening(inventory_obj, protocol, info, no_clause)
        assert any("must cite an exclude clause_id" in message for message in errors), errors
        passed.append("exclusion without a valid exclude clause rejected")

        fake_quote = base_screening()
        fake_quote[2]["round1"]["quote"] = "this study was retracted for fraud"
        errors, _ = module.validate_screening(inventory_obj, protocol, info, fake_quote)
        assert any("not found verbatim" in message for message in errors), errors
        passed.append("non-verbatim exclusion evidence rejected")

        no_fulltext = base_screening()
        no_fulltext[0]["round2"]["fulltext_available"] = False
        errors, _ = module.validate_screening(inventory_obj, protocol, info, no_fulltext)
        assert any("fulltext_available=true" in message for message in errors), errors
        passed.append("full-text inclusion without available full text rejected")

        bad_na = base_screening()
        bad_na[2]["round2"]["decision"] = "include"
        bad_na[2]["round2"].update({"clause_id": "I1", "fulltext_available": True, "field": "abstract", "quote": "children with condition Q", "reason": "x"})
        errors, _ = module.validate_screening(inventory_obj, protocol, info, bad_na)
        assert any("not_applicable in round2" in message for message in errors), errors
        passed.append("round1-excluded record cannot re-enter round2")

        no_gap = base_screening()
        no_gap[4]["round2"]["gap"] = ""
        errors, _ = module.validate_screening(inventory_obj, protocol, info, no_gap)
        assert any("round2.gap" in message for message in errors), errors
        passed.append("pending decision must state the missing information")

        tampered_grade = base_quality()
        tampered_grade[1]["grade"] = "high"
        errors = module.validate_quality(inventory_obj, protocol, info, screening_audit, tampered_grade)
        assert any("computed grade 'moderate'" in message for message in errors), errors
        passed.append("quality grade must equal the deterministic computed grade")

        out_of_range = base_quality()
        out_of_range[0]["scores"]["design"] = 4
        errors = module.validate_quality(inventory_obj, protocol, info, screening_audit, out_of_range)
        assert any("scores.design must be integer 0..3" in message for message in errors), errors
        passed.append("out-of-range quality score rejected")

        excluded_appraisal = base_quality()
        excluded_appraisal.append({"source_id": "S4", "scores": {"design": 1, "reporting": 1, "relevance": 1},
                                   "evidence": [{"field": "abstract", "quote": "observational cohort"}], "grade": "low", "note": "n/a"})
        errors = module.validate_quality(inventory_obj, protocol, info, screening_audit, excluded_appraisal)
        assert any("not in the included set" in message for message in errors), errors
        passed.append("excluded study cannot receive quality appraisal")

        excluded_support = base_synthesis()
        excluded_support["claims"][0]["evidence"] = [{"source_id": "S4", "field": "abstract", "quote": "observational cohort"}]
        errors, _ = module.validate_synthesis(inventory_obj, screening_audit, excluded_support)
        assert any("cannot support a claim" in message for message in errors), errors
        passed.append("claim supported by excluded source rejected")

        fabricated = base_synthesis()
        fabricated["claims"][0]["evidence"] = [{"source_id": "S9", "field": "abstract", "quote": "a miracle cure"}]
        errors, _ = module.validate_synthesis(inventory_obj, screening_audit, fabricated)
        assert any("unknown source_id 'S9'" in message for message in errors), errors
        passed.append("fabricated reference rejected")

        one_sided = base_synthesis()
        one_sided["claims"][1]["evidence"] = one_sided["claims"][1]["evidence"][:1]
        errors, _ = module.validate_synthesis(inventory_obj, screening_audit, one_sided)
        assert any("two distinct included sources" in message for message in errors), errors
        passed.append("conflict claim requires both sides")

        bad_gap = base_synthesis()
        bad_gap["claims"][2]["search_scope"] = ""
        errors, _ = module.validate_synthesis(inventory_obj, screening_audit, bad_gap)
        assert any("search_scope" in message for message in errors), errors
        bad_gap = base_synthesis()
        bad_gap["claims"][2]["text"] = "该问题尚无人研究，本综述穷尽全部文献。"
        errors, _ = module.validate_synthesis(inventory_obj, screening_audit, bad_gap)
        assert any("unsupported absolute claim" in message for message in errors), errors
        passed.append("gap needs bounded scope; global-absence claims rejected")

        bad_flow = base_synthesis()
        bad_flow["flow"]["included"] = 5
        errors, _ = module.validate_synthesis(inventory_obj, screening_audit, bad_flow)
        assert any("flow does not match" in message for message in errors), errors
        passed.append("inflated flow counts rejected")

        no_quote_result = final_result(screening_audit, quality_audit, review_audit)
        for claim in no_quote_result["claims"]:
            for proof in claim["evidence"]:
                proof["quote"] = "paraphrased, not verbatim"
        write(work / "no-quote.json", no_quote_result)
        rejected = run(["check", "--inventory", str(inventory_path), "--screening", str(screening_path),
                        "--quality", str(quality_path), "--review", str(review_path), "--result", str(work / "no-quote.json")], 1)
        assert any("no verbatim input quote" in message for message in rejected["errors"]), rejected
        passed.append("final claim without verbatim backlink rejected")

        partial = final_result(screening_audit, quality_audit, review_audit)
        partial["status"] = "partial"
        write(work / "partial.json", partial)
        rejected = run(["check", "--inventory", str(inventory_path), "--screening", str(screening_path),
                        "--quality", str(quality_path), "--review", str(review_path), "--result", str(work / "partial.json")], 1)
        assert any("partial or unfinished" in message for message in rejected["errors"]), rejected
        passed.append("partial delivery cannot pass final gate")

        nested_bad = final_result(screening_audit, quality_audit, review_audit)
        nested_bad["claims"][0]["evidence"][0]["quote"] = 7
        write(work / "nested-bad.json", nested_bad)
        rejected = run(["check", "--inventory", str(inventory_path), "--screening", str(screening_path),
                        "--quality", str(quality_path), "--review", str(review_path), "--result", str(work / "nested-bad.json")], 1)
        assert any("expected type string" in message for message in rejected["errors"]), rejected
        passed.append("nested evidence type rejected by JSON Schema")

        first_hash = hashlib.sha256(screening_path.read_bytes()).hexdigest()
        run(["screen", "--inventory", str(inventory_path), "--protocol", str(work / "protocol.json"),
             "--screening", str(work / "screening.json"), "--out", str(screening_path)])
        assert first_hash == hashlib.sha256(screening_path.read_bytes()).hexdigest()
        passed.append("repeat screening byte-identical")

        empty_case = base_case()
        empty_case["case_id"] = "synthetic-review-empty"
        empty_case["sources"] = []
        write(work / "empty-case.json", empty_case)
        run(["extract", "--case", str(work / "empty-case.json"), "--out", str(work / "empty")])
        empty_inventory_path = work / "empty/inventory.json"
        empty_inventory = json.loads(empty_inventory_path.read_text(encoding="utf-8"))
        empty_inventory["sources_verified"] = True
        write(empty_inventory_path, empty_inventory)
        write(work / "empty/screening.json", [])
        write(work / "empty/quality.json", [])
        empty_synthesis = {"claims": [], "flow": {"identified": 0, "round1_excluded": 0, "round2_excluded": 0, "pending": 0, "included": 0},
                           "scope_statement": "未提供来源；无法形成综述结论。"}
        write(work / "empty/synthesis.json", empty_synthesis)
        run(["screen", "--inventory", str(empty_inventory_path), "--protocol", str(work / "protocol.json"),
             "--screening", str(work / "empty/screening.json"), "--out", str(work / "empty/screening-audit.json")])
        run(["quality", "--inventory", str(empty_inventory_path), "--protocol", str(work / "protocol.json"),
             "--screening", str(work / "empty/screening-audit.json"), "--quality", str(work / "empty/quality.json"), "--out", str(work / "empty/quality-audit.json")])
        run(["synthesize", "--inventory", str(empty_inventory_path), "--screening", str(work / "empty/screening-audit.json"),
             "--quality", str(work / "empty/quality-audit.json"), "--synthesis", str(work / "empty/synthesis.json"), "--out", str(work / "empty/review-audit.json")])
        empty_screening = json.loads((work / "empty/screening-audit.json").read_text(encoding="utf-8"))
        empty_quality = json.loads((work / "empty/quality-audit.json").read_text(encoding="utf-8"))
        empty_review = json.loads((work / "empty/review-audit.json").read_text(encoding="utf-8"))
        empty_result = final_result(empty_screening, empty_quality, empty_review)
        empty_result["uncertainty"] = ["no sources were provided; nothing can be concluded"]
        write(work / "empty/result.json", empty_result)
        run(["check", "--inventory", str(empty_inventory_path), "--screening", str(work / "empty/screening-audit.json"),
             "--quality", str(work / "empty/quality-audit.json"), "--review", str(work / "empty/review-audit.json"), "--result", str(work / "empty/result.json")])
        passed.append("empty input yields honest empty pipeline delivery")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
