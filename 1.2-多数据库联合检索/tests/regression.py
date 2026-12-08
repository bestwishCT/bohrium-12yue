#!/usr/bin/env python3
"""Synthetic regression for the multi-database union search skill (1.2).

Positive and negative cases only; no official case answers. Run: python3 regression.py
"""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/federation.py"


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


def base_case():
    return {
        "case_id": "synthetic-federation-001",
        "research_question": "Which additives improve perovskite solar cell stability?",
        "databases": [
            {
                "name": "crossref",
                "status": "ok",
                "query": {"query.bibliographic": "perovskite stability additive"},
                "records": [
                    {"title": "Stable perovskite solar cells via additive engineering", "authors": ["Wei Zhang", "Na Li"], "year": 2024, "journal": "Nature Energy", "doi": "10.1000/demo.2024.001", "type": "journal-article"},
                    {"title": "Stable perovskite solar cells via additive engineering", "authors": ["Wei Zhang", "Na Li"], "year": 2024, "container-title": "Nat. Energy", "doi": "https://doi.org/10.1000/demo.2024.001"},
                    {"title": "Machine learning for battery electrolyte discovery", "authors": ["Hao Chen"], "year": 2023, "journal": "Joule", "doi": "10.1000/demo.2023.007", "type": "journal-article"},
                ],
            },
            {
                "name": "europepmc",
                "status": "ok",
                "query": "perovskite stability TITLE_ABS",
                "records": [
                    {"title": "Stable perovskite solar cells via additive engineering", "authors": [{"family": "Zhang", "given": "Wei"}, {"family": "Li", "given": "Na"}], "year": 2024, "journal": "Nature energy", "doi": "10.1000/demo.2024.001"},
                    {"title": "Perovskite stability under humid conditions", "authors": ["Maria Gomez"], "year": 2022, "journal": "ACS Energy Letters"},
                ],
            },
            {"name": "semanticscholar", "status": "rate_limited", "query": "perovskite stability", "records": []},
        ],
    }


def schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["case_id", "status", "merged_records", "coverage", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "merged_records": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["cluster_id", "members", "basis", "fields"],
                    "properties": {
                        "cluster_id": {"type": "string", "minLength": 1},
                        "members": {"type": "array", "minItems": 1, "items": {"type": "string"}},
                        "basis": {"type": "string", "enum": ["single_record", "doi_exact", "title_author_year", "manual"]},
                        "fields": {"type": "object"},
                    },
                },
            },
            "coverage": {"type": "object"},
            "uncertainty": {"type": "array"},
        },
    }


def base_decisions():
    return {
        "field_priority": ["crossref", "europepmc", "semanticscholar"],
        "clusters": [
            {"cluster_id": "C001", "members": ["crossref#001", "crossref#002", "europepmc#001"], "basis": "doi_exact", "evidence": [], "notes": "same normalized DOI across three responses"},
            {"cluster_id": "C002", "members": ["crossref#003"], "basis": "single_record", "evidence": [], "notes": ""},
            {"cluster_id": "C003", "members": ["europepmc#002"], "basis": "single_record", "evidence": [], "notes": ""},
        ],
        "conflict_resolutions": [
            {"cluster_id": "C001", "field": "venue", "chosen_value": "Nature Energy", "rule": "source_priority", "rationale": "crossref is the declared priority source"}
        ],
    }


def final_result(merged):
    return {
        "case_id": merged["case_id"],
        "status": "complete",
        "merged_records": copy.deepcopy(merged["merged_records"]),
        "coverage": copy.deepcopy(merged["coverage"]),
        "uncertainty": copy.deepcopy(merged["uncertainty"]),
    }


def merge_with(work, inventory_path, decisions, name="merged.json", expected=0):
    decisions_path = work / f"{name}.decisions.json"
    write(decisions_path, decisions)
    out = work / name
    payload = run(["merge", "--inventory", str(inventory_path), "--decisions", str(decisions_path), "--out", str(out)], expected)
    return payload, out


def main():
    passed = []
    case = base_case()
    case["output_contract"] = schema()
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        case_path = work / "case.json"
        write(case_path, case)
        extracted = run(["extract", "--case", str(case_path), "--out", str(work)])
        assert extracted["record_count"] == 5 and extracted["database_count"] == 3
        assert extracted["suggested_duplicate_groups"] >= 1
        inventory_path = work / "inventory.json"
        passed.append("extract inventories 3 databases and 5 raw records with source paths")

        merge_with(work, inventory_path, base_decisions(), "blocked.json", 1)
        passed.append("unverified inventory blocks merge")

        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        inventory["inventory_verified"] = True
        write(inventory_path, inventory)
        payload, merged_path = merge_with(work, inventory_path, base_decisions())
        merged = json.loads(merged_path.read_text(encoding="utf-8"))
        assert merged["summary"] == {"input_records": 5, "cluster_count": 3, "duplicate_records_merged": 2, "conflicts_resolved": 1}
        by_id = {item["cluster_id"]: item for item in merged["merged_records"]}
        assert by_id["C001"]["fields"]["venue"]["value"] == "Nature Energy"
        assert by_id["C001"]["fields"]["venue"]["provenance"]["db"] == "crossref"
        assert by_id["C001"]["fields"]["doi"]["provenance"]["raw_key"] == "doi"
        assert by_id["C003"]["fields"]["doi"]["status"] == "missing"
        assert merged["coverage"]["failed_databases"] == [{"name": "semanticscholar", "status": "rate_limited", "query": "perovskite stability"}]
        assert set(merged["coverage"]["single_source_clusters"]) == {"C002", "C003"}
        assert any("semanticscholar" in gap for gap in merged["uncertainty"])
        assert [item["cluster_id"] for item in merged["merged_records"]] == ["C002", "C003", "C001"]
        passed.append("doi dedup, priority merge, field provenance, missing fields and failed-db gap reported")

        result_path = work / "result.json"
        write(result_path, final_result(merged))
        checked = run(["check", "--inventory", str(inventory_path), "--merged", str(merged_path), "--result", str(result_path)])
        assert checked["status"] == "checked", checked
        passed.append("valid recursive-schema delivery accepted")

        first_hash = hashlib.sha256(merged_path.read_bytes()).hexdigest()
        merge_with(work, inventory_path, base_decisions())
        assert first_hash == hashlib.sha256(merged_path.read_bytes()).hexdigest()
        passed.append("repeat merge byte-identical")

        bad = base_decisions()
        bad["clusters"][1]["members"] = ["crossref#999"]
        payload, _ = merge_with(work, inventory_path, bad, "bad-pointer.json", 1)
        assert any("unknown member" in message for message in payload["errors"])
        passed.append("unknown member pointer rejected")

        bad = base_decisions()
        bad["clusters"][2]["members"] = []
        merge_with(work, inventory_path, bad, "missing-record.json", 1)
        passed.append("record omitted from all clusters rejected")

        bad = base_decisions()
        bad["clusters"][1]["members"].append("crossref#001")
        merge_with(work, inventory_path, bad, "double-assign.json", 1)
        passed.append("record assigned to two clusters rejected")

        bad = base_decisions()
        bad["clusters"][0]["members"] = ["crossref#001", "crossref#003"]
        bad["conflict_resolutions"] = []
        merge_with(work, inventory_path, bad, "fake-doi.json", 1)
        passed.append("doi_exact basis with differing DOIs rejected")

        bad = base_decisions()
        bad["conflict_resolutions"] = []
        payload, _ = merge_with(work, inventory_path, bad, "unresolved.json", 1)
        assert any("unresolved conflict" in message for message in payload["errors"])
        passed.append("unresolved field conflict rejected")

        bad = base_decisions()
        bad["conflict_resolutions"][0]["chosen_value"] = "Nature Energy (unabridged)"
        merge_with(work, inventory_path, bad, "fabricated-value.json", 1)
        passed.append("resolution value not present in any member rejected")

        bad = base_decisions()
        bad["conflict_resolutions"][0]["chosen_value"] = "Nat. Energy"
        merge_with(work, inventory_path, bad, "wrong-priority.json", 1)
        passed.append("source_priority resolution must follow declared database priority")

        bad = base_decisions()
        bad["field_priority"] = ["crossref", "europepmc", "scopus"]
        merge_with(work, inventory_path, bad, "bad-priority.json", 1)
        passed.append("field_priority with unknown database rejected")

        bad = base_decisions()
        bad["clusters"] = [
            {"cluster_id": "C001", "members": ["crossref#001", "crossref#002", "europepmc#001"], "basis": "doi_exact", "evidence": [], "notes": ""},
            {"cluster_id": "C002", "members": ["crossref#003", "europepmc#002"], "basis": "manual", "evidence": [{"record_id": "crossref#003", "field": "title", "quote": "These two papers are definitely the same study"}], "notes": "claimed same study"},
        ]
        payload, _ = merge_with(work, inventory_path, bad, "fake-evidence.json", 1)
        assert any("not found verbatim" in message for message in payload["errors"])
        passed.append("fabricated manual-merge evidence rejected")

        tampered = copy.deepcopy(merged)
        tampered["merged_records"][2]["fields"]["title"]["provenance"]["source_path"] = "$.databases[0].records[9]"
        write(work / "tampered-merged.json", tampered)
        write(work / "tampered-result.json", final_result(tampered))
        rejected = run(["check", "--inventory", str(inventory_path), "--merged", str(work / "tampered-merged.json"), "--result", str(work / "tampered-result.json")], 1)
        assert any("provenance pointer" in message for message in rejected["errors"])
        passed.append("tampered provenance pointer rejected at final gate")

        dropped = final_result(merged)
        dropped["merged_records"] = dropped["merged_records"][:2]
        write(work / "dropped-result.json", dropped)
        rejected = run(["check", "--inventory", str(inventory_path), "--merged", str(merged_path), "--result", str(work / "dropped-result.json")], 1)
        assert any("covers 2 of 3" in message for message in rejected["errors"])
        passed.append("result dropping a cluster rejected")

        typed = final_result(merged)
        typed["merged_records"][0]["members"] = "crossref#003"
        write(work / "typed-result.json", typed)
        rejected = run(["check", "--inventory", str(inventory_path), "--merged", str(merged_path), "--result", str(work / "typed-result.json")], 1)
        assert any("expected type array" in message for message in rejected["errors"])
        passed.append("nested schema type violation rejected")

        partial = final_result(merged)
        partial["status"] = "partial"
        write(work / "partial-result.json", partial)
        rejected = run(["check", "--inventory", str(inventory_path), "--merged", str(merged_path), "--result", str(work / "partial-result.json")], 1)
        assert any("partial or unfinished" in message for message in rejected["errors"])
        passed.append("partial delivery cannot pass final gate")

        empty_case = {"case_id": "synthetic-federation-empty", "databases": [], "output_contract": schema()}
        write(work / "empty-case.json", empty_case)
        empty_extract = run(["extract", "--case", str(work / "empty-case.json"), "--out", str(work / "empty")])
        assert empty_extract["record_count"] == 0
        empty_inventory_path = work / "empty/inventory.json"
        empty_inventory = json.loads(empty_inventory_path.read_text(encoding="utf-8"))
        empty_inventory["inventory_verified"] = True
        write(empty_inventory_path, empty_inventory)
        template = json.loads((work / "empty/merge.template.json").read_text(encoding="utf-8"))
        _, empty_merged_path = merge_with(work, empty_inventory_path, template, "empty-merged.json")
        empty_merged = json.loads(empty_merged_path.read_text(encoding="utf-8"))
        assert empty_merged["summary"]["cluster_count"] == 0
        write(work / "empty-result.json", final_result(empty_merged))
        run(["check", "--inventory", str(empty_inventory_path), "--merged", str(empty_merged_path), "--result", str(work / "empty-result.json")])
        passed.append("empty input produces valid empty delivery without fabricated records")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
