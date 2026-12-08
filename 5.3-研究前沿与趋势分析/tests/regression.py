#!/usr/bin/env python3
"""Synthetic positive/negative regression for the trend-analysis skill (offline, deterministic)."""
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/trend_analysis.py"


def load_module():
    spec = importlib.util.spec_from_file_location("trend_analysis", SCRIPT)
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
        "required": ["case_id", "status", "stats", "topics", "assignments", "phases", "representatives", "claims", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "stats": {"type": "object"},
            "claims": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["claim_id", "text", "kind", "evidence"],
                    "properties": {
                        "claim_id": {"type": "string"},
                        "text": {"type": "string", "minLength": 1},
                        "kind": {"type": "string", "enum": ["trend", "evolution", "representative", "gap", "synthesis"]},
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
        "case_id": "synthetic-trend-001",
        "research_question": "How did CO2-reduction catalyst research evolve in this snapshot, and what remains open?",
        "output_contract": schema(),
        "sources": [
            {"source_id": "S1", "title": "Alloy catalysts 2018", "year": 2018, "year_basis": "print",
             "abstract": "We report alloy catalysts for CO2 reduction with high selectivity."},
            {"source_id": "S2", "title": "Alloy catalysts 2019", "year": 2019, "year_basis": "print",
             "abstract": "Alloy catalysts remain the dominant approach for CO2 reduction."},
            {"source_id": "S3", "title": "Bridge 2020", "year": 2020, "year_basis": "online",
             "abstract": "We bridge alloy catalysts and single-atom catalysts in one framework."},
            {"source_id": "S4", "title": "Single-atom 2021", "year": 2021, "year_basis": "online",
             "abstract": "Single-atom catalysts achieve near-unity atomic efficiency for CO2 reduction."},
            {"source_id": "S5", "title": "Single-atom 2022", "year": 2022, "year_basis": "online",
             "abstract": "Single-atom catalysts scale to industrial current densities."},
            {"source_id": "S6", "title": "Single-atom 2023", "year": 2023, "year_basis": "online",
             "abstract": "Single-atom catalysts now dominate new reports in this snapshot."},
            {"source_id": "S7", "title": "Durability 2024", "year": 2024, "year_basis": "online",
             "abstract": "Durability beyond 100 hours remains unresolved for single-atom catalysts."},
            {"source_id": "S8", "title": "Undated perspective", "year": None,
             "abstract": "A single-atom catalysts perspective without a publication year."},
        ],
    }


def base_analysis():
    return {
        "topics": [
            {"topic_id": "T1", "canonical_term": "alloy catalysts", "aliases": ["合金催化剂"], "definition": "multi-metallic catalysts for CO2 reduction"},
            {"topic_id": "T2", "canonical_term": "single-atom catalysts", "aliases": ["单原子催化剂"], "definition": "isolated metal atoms on supports for CO2 reduction"},
        ],
        "assignments": [
            {"source_id": "S1", "topic_ids": ["T1"], "field": "abstract", "quote": "alloy catalysts for CO2 reduction"},
            {"source_id": "S2", "topic_ids": ["T1"], "field": "abstract", "quote": "Alloy catalysts remain the dominant approach"},
            {"source_id": "S3", "topic_ids": ["T1", "T2"], "field": "abstract", "quote": "bridge alloy catalysts and single-atom catalysts"},
            {"source_id": "S4", "topic_ids": ["T2"], "field": "abstract", "quote": "Single-atom catalysts achieve near-unity atomic efficiency"},
            {"source_id": "S5", "topic_ids": ["T2"], "field": "abstract", "quote": "Single-atom catalysts scale to industrial current densities"},
            {"source_id": "S6", "topic_ids": ["T2"], "field": "abstract", "quote": "Single-atom catalysts now dominate new reports"},
            {"source_id": "S7", "topic_ids": ["T2"], "field": "abstract", "quote": "Durability beyond 100 hours remains unresolved"},
            {"source_id": "S8", "topic_ids": ["T2"], "field": "abstract", "quote": "single-atom catalysts perspective"},
        ],
        "phases": [
            {"phase_id": "P1", "name": "alloy-dominated", "start_year": 2018, "end_year": 2020,
             "basis": "alloy catalysts are the dominant approach until the bridge work appears",
             "evidence": [{"source_id": "S2", "field": "abstract", "quote": "Alloy catalysts remain the dominant approach"}]},
            {"phase_id": "P2", "name": "single-atom rise", "start_year": 2021, "end_year": 2024,
             "basis": "single-atom catalysts take over from 2021 onward",
             "evidence": [{"source_id": "S4", "field": "abstract", "quote": "Single-atom catalysts achieve near-unity atomic efficiency"}]},
        ],
        "representatives": [
            {"phase_id": "P1", "source_id": "S1", "criterion": "method_first",
             "rationale": "first report of the alloy approach in the snapshot", "field": "abstract", "quote": "alloy catalysts for CO2 reduction"},
            {"phase_id": "P2", "source_id": "S4", "criterion": "milestone",
             "rationale": "first single-atom work reaching near-unity atomic efficiency", "field": "abstract", "quote": "Single-atom catalysts achieve near-unity atomic efficiency"},
        ],
        "phases_without_representative": [],
        "claims": [
            {"claim_id": "C1", "kind": "trend", "text": "2018–2020 年快照产出为 3 篇，2021–2023 年为 3 篇。",
             "stat_refs": [{"path": "windows.W1.count", "value": 3}, {"path": "windows.W2.count", "value": 3}],
             "evidence": [{"source_id": "S1", "field": "abstract", "quote": "alloy catalysts for CO2 reduction"}],
             "uncertainty": "counts reflect the snapshot only"},
            {"claim_id": "C2", "kind": "evolution", "text": "The field shifts from alloy catalysts to single-atom catalysts.",
             "from_term": "alloy catalysts", "to_term": "single-atom catalysts", "why": "atomic efficiency motivates the shift",
             "evidence": [{"source_id": "S1", "field": "abstract", "quote": "alloy catalysts for CO2 reduction"},
                          {"source_id": "S4", "field": "abstract", "quote": "Single-atom catalysts achieve near-unity atomic efficiency"}],
             "uncertainty": "term drift within the snapshot"},
            {"claim_id": "C3", "kind": "gap", "text": "Durability beyond long operation is still open.",
             "gap_type": "unresolved_problem",
             "exclusion_basis": "snapshot abstracts over 2018-2024 were checked; none reports a durability solution",
             "evidence": [{"source_id": "S7", "field": "abstract", "quote": "Durability beyond 100 hours remains unresolved"}],
             "uncertainty": "bounded to the snapshot"},
            {"claim_id": "C4", "kind": "representative", "text": "S1 is the early-phase representative.", "source_id": "S1",
             "evidence": [{"source_id": "S1", "field": "abstract", "quote": "alloy catalysts for CO2 reduction"}],
             "uncertainty": ""},
            {"claim_id": "C5", "kind": "synthesis", "text": "Single-atom catalysts dominate recent snapshot reports.",
             "evidence": [{"source_id": "S6", "field": "abstract", "quote": "Single-atom catalysts now dominate new reports"}],
             "uncertainty": "snapshot-bounded"},
        ],
    }


def final_result(audit):
    return {
        "case_id": audit["case_id"],
        "status": "complete",
        "scope_statement": audit["scope_statement"],
        "stats": copy.deepcopy(audit["stats"]),
        "topics": copy.deepcopy(audit["topics"]),
        "assignments": copy.deepcopy(audit["assignments"]),
        "phases": copy.deepcopy(audit["phases"]),
        "representatives": copy.deepcopy(audit["representatives"]),
        "phases_without_representative": copy.deepcopy(audit["phases_without_representative"]),
        "claims": copy.deepcopy(audit["claims"]),
        "uncertainty": ["finite snapshot; no global recall", "S8 is undated and excluded from yearly counts"],
    }


def main():
    module = load_module()
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        write(work / "case.json", base_case())
        write(work / "analysis.json", base_analysis())
        extracted = run(["extract", "--case", str(work / "case.json"), "--out", str(work)])
        assert extracted["source_count"] == 8
        inventory_path = work / "inventory.json"
        run(["analyze", "--inventory", str(inventory_path), "--analysis", str(work / "analysis.json"), "--out", str(work / "blocked.json")], 1)
        passed.append("unverified source inventory blocked")

        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        inventory["sources_verified"] = True
        write(inventory_path, inventory)
        audit_path = work / "audit.json"
        analyzed = run(["analyze", "--inventory", str(inventory_path), "--analysis", str(work / "analysis.json"), "--out", str(audit_path), "--window", "3"])
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        assert audit["stats"]["yearly"] == {"2018": 1, "2019": 1, "2020": 1, "2021": 1, "2022": 1, "2023": 1, "2024": 1}
        assert audit["stats"]["undated_source_ids"] == ["S8"]
        assert [w["count"] for w in audit["stats"]["windows"]] == [3, 3, 1]
        assert analyzed["summary"]["trend_claim_count"] == 1
        passed.append("recomputable yearly/window stats with undated handling")

        result_path = work / "result.json"
        write(result_path, final_result(audit))
        checked = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(result_path)])
        assert checked["status"] == "checked", checked
        passed.append("valid trend delivery accepted with recursive schema")

        fabricated = base_analysis()
        fabricated["assignments"][0]["source_id"] = "S9"
        errors, _, _ = module.validate_analysis(inventory, fabricated, 3)
        assert any("unknown source_id 'S9'" in message for message in errors), errors
        passed.append("fabricated source rejected")

        fake_quote = base_analysis()
        fake_quote["assignments"][0]["quote"] = "a landmark that never appears in the abstract"
        errors, _, _ = module.validate_analysis(inventory, fake_quote, 3)
        assert any("not found verbatim" in message for message in errors), errors
        passed.append("non-verbatim assignment quote rejected")

        missing_assignment = base_analysis()
        missing_assignment["assignments"] = missing_assignment["assignments"][:7]
        errors, _, _ = module.validate_analysis(inventory, missing_assignment, 3)
        assert any("without topic assignment" in message and "S8" in message for message in errors), errors
        passed.append("every source needs a topic assignment or reason")

        wrong_stat = base_analysis()
        wrong_stat["claims"][0]["stat_refs"][0]["value"] = 99
        errors, _, _ = module.validate_analysis(inventory, wrong_stat, 3)
        assert any("stat value" in message for message in errors), errors
        passed.append("trend claim with wrong stat value rejected")

        no_stat = base_analysis()
        no_stat["claims"][0]["stat_refs"] = []
        errors, _, _ = module.validate_analysis(inventory, no_stat, 3)
        assert any("stat_refs" in message for message in errors), errors
        passed.append("trend claim without stat backlink rejected")

        unsupported_number = base_analysis()
        unsupported_number["claims"][0]["text"] = "快照产出为 5 篇。"
        unsupported_number["claims"][0]["stat_refs"] = [{"path": "windows.W1.count", "value": 3}]
        errors, _, _ = module.validate_analysis(inventory, unsupported_number, 3)
        assert any("not backed by a cited stat" in message or "does not appear" in message for message in errors), errors
        passed.append("trend number not backed by statistics rejected")

        single_source = base_analysis()
        single_source["claims"][1]["evidence"] = single_source["claims"][1]["evidence"][:1]
        errors, _, _ = module.validate_analysis(inventory, single_source, 3)
        assert any("two distinct sources" in message for message in errors), errors
        passed.append("evolution claim needs cross-source evidence")

        no_basis_gap = base_analysis()
        no_basis_gap["claims"][2]["exclusion_basis"] = ""
        errors, _, _ = module.validate_analysis(inventory, no_basis_gap, 3)
        assert any("exclusion_basis" in message for message in errors), errors
        banned_gap = base_analysis()
        banned_gap["claims"][2]["text"] = "该方向尚无人研究，属于国际首创空白。"
        errors, _, _ = module.validate_analysis(inventory, banned_gap, 3)
        assert any("unsupported absolute claim" in message for message in errors), errors
        passed.append("gap needs exclusion basis; search-miss-as-absence rejected")

        out_of_phase = base_analysis()
        out_of_phase["representatives"][0]["phase_id"] = "P2"
        errors, _, _ = module.validate_analysis(inventory, out_of_phase, 3)
        assert any("outside the phase range" in message for message in errors), errors
        passed.append("representative outside its phase year range rejected")

        citation_only = base_analysis()
        for rep in citation_only["representatives"]:
            rep["criterion"] = "snapshot_most_cited"
        errors, _, _ = module.validate_analysis(inventory, citation_only, 3)
        assert any("solely on snapshot citation counts" in message for message in errors), errors
        passed.append("citation-only representative selection rejected")

        overlap = base_analysis()
        overlap["phases"][1]["start_year"] = 2020
        errors, _, _ = module.validate_analysis(inventory, overlap, 3)
        assert any("overlap" in message for message in errors), errors
        gap_phase = base_analysis()
        gap_phase["phases"][1]["start_year"] = 2022
        errors, _, _ = module.validate_analysis(inventory, gap_phase, 3)
        assert any("year gap" in message for message in errors), errors
        passed.append("overlapping or gapped phases rejected")

        run(["analyze", "--inventory", str(inventory_path), "--analysis", str(work / "analysis.json"), "--out", str(work / "w0.json"), "--window", "0"], 1)
        run(["analyze", "--inventory", str(inventory_path), "--analysis", str(work / "analysis.json"), "--out", str(work / "wneg.json"), "--window", "-2"], 1)
        passed.append("non-positive window size rejected")

        tampered = final_result(audit)
        tampered["stats"]["yearly"]["2024"] = 99
        write(work / "tampered.json", tampered)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(work / "tampered.json")], 1)
        assert any("stats differ" in message for message in rejected["errors"]), rejected
        passed.append("tampered result statistics rejected")

        dropped_claim = final_result(audit)
        dropped_claim["claims"] = dropped_claim["claims"][:-1]
        write(work / "dropped.json", dropped_claim)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(work / "dropped.json")], 1)
        assert any("claims ids differ" in message for message in rejected["errors"]), rejected
        passed.append("dropped claim rejected at final gate")

        no_quote = final_result(audit)
        for claim in no_quote["claims"]:
            for proof in claim["evidence"]:
                proof["quote"] = "paraphrased, not the original wording"
        write(work / "no-quote.json", no_quote)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(work / "no-quote.json")], 1)
        assert any("no verbatim input quote" in message for message in rejected["errors"]), rejected
        passed.append("final claim without verbatim backlink rejected")

        partial = final_result(audit)
        partial["status"] = "partial"
        write(work / "partial.json", partial)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(work / "partial.json")], 1)
        assert any("partial or unfinished" in message for message in rejected["errors"]), rejected
        passed.append("partial delivery cannot pass final gate")

        nested_bad = final_result(audit)
        nested_bad["claims"][0]["evidence"][0]["quote"] = 7
        write(work / "nested-bad.json", nested_bad)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(audit_path), "--result", str(work / "nested-bad.json")], 1)
        assert any("expected type string" in message for message in rejected["errors"]), rejected
        passed.append("nested evidence type rejected by JSON Schema")

        first_hash = hashlib.sha256(audit_path.read_bytes()).hexdigest()
        run(["analyze", "--inventory", str(inventory_path), "--analysis", str(work / "analysis.json"), "--out", str(audit_path), "--window", "3"])
        assert first_hash == hashlib.sha256(audit_path.read_bytes()).hexdigest()
        passed.append("repeat analysis byte-identical")

        empty_case = base_case()
        empty_case["case_id"] = "synthetic-trend-empty"
        empty_case["sources"] = []
        write(work / "empty-case.json", empty_case)
        run(["extract", "--case", str(work / "empty-case.json"), "--out", str(work / "empty")])
        empty_inventory_path = work / "empty/inventory.json"
        empty_inventory = json.loads(empty_inventory_path.read_text(encoding="utf-8"))
        empty_inventory["sources_verified"] = True
        write(empty_inventory_path, empty_inventory)
        empty_analysis = {key: [] for key in base_analysis()}
        write(work / "empty/analysis.json", empty_analysis)
        run(["analyze", "--inventory", str(empty_inventory_path), "--analysis", str(work / "empty/analysis.json"), "--out", str(work / "empty/audit.json")])
        empty_audit = json.loads((work / "empty/audit.json").read_text(encoding="utf-8"))
        assert empty_audit["stats"]["yearly"] == {} and empty_audit["stats"]["windows"] == []
        empty_result = final_result(empty_audit)
        empty_result["uncertainty"] = ["no sources were provided; no trend can be computed"]
        write(work / "empty/result.json", empty_result)
        run(["check", "--inventory", str(empty_inventory_path), "--audit", str(work / "empty/audit.json"), "--result", str(work / "empty/result.json")])
        fabricated_empty = {key: [] for key in base_analysis()}
        fabricated_empty["claims"] = [dict(base_analysis()["claims"][0])]
        errors, _, _ = module.validate_analysis(empty_inventory, fabricated_empty, 3)
        assert any("empty input cannot have claims" in message for message in errors), errors
        passed.append("empty input yields honest empty stats; invented trends rejected")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
