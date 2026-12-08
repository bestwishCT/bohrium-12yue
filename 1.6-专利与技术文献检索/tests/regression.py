#!/usr/bin/env python3
"""Synthetic regression for the patent and technical literature search skill (1.6).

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
SCRIPT = ROOT.parent / "submission/scripts/patents.py"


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
        "case_id": "synthetic-patent-001",
        "as_of": "2025-06-01",
        "sources": [
            {"name": "uspto", "tier": "green", "license_note": "official public records", "query_date": "2025-05-20", "version": "2025-05"},
            {"name": "espacenet", "tier": "yellow", "license_note": "aggregated bibliographic data; attribution required", "query_date": "2025-05-25"},
            {"name": "commercial_db", "tier": "red", "license_note": "restricted license; no text display", "query_date": "2025-05-10"},
            {"name": "crossref", "tier": "green", "license_note": "open bibliographic metadata", "query_date": "2025-05-22"},
        ],
        "patent_records": [
            {"source": "uspto", "number": "US 10,123,456 B2", "number_type": "grant", "title": "Solid-state battery electrolyte and method", "claims": [{"claim_id": "1", "text": "A solid electrolyte comprising a garnet-type oxide and a polymer binder."}], "priority_numbers": ["US16/123456"], "application_number": "US16/123456", "ipc": ["H01M 10/052"], "legal_status": {"status": "granted", "effective_date": "2018-11-13", "note": "USPTO register entry: granted, maintenance fees paid"}},
            {"source": "espacenet", "number": "EP3456789A1", "title": "Garnet electrolyte for lithium cells", "priority_numbers": ["US16/123456"], "legal_status": {"status": "pending", "note": "Espacenet aggregate: application pending examination"}},
            {"source": "uspto", "number": "US20210123456A1", "number_type": "publication", "title": "Coated cathode particles", "priority_numbers": ["US17/999888"], "legal_status": {"status": "pending", "note": "USPTO: application under examination"}},
            {"source": "commercial_db", "number": "CN112345678B", "title": "Composite cathode coating"},
        ],
        "technical_records": [
            {"source": "crossref", "title": "Garnet-type solid electrolytes: a review", "doi": "10.1000/demo.tech.001", "year": 2023},
        ],
        "queries": [
            {"query_id": "PQ1", "type": "number", "expression": "priority US16/123456 family lookup", "sources": ["uspto", "espacenet"]},
            {"query_id": "PQ2", "type": "topic", "expression": "garnet solid electrolyte H01M10/052", "sources": ["crossref", "uspto"]},
        ],
    }


def schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["case_id", "status", "as_of", "families", "legal_status", "technical_literature", "authorization", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "as_of": {"type": "string", "pattern": "^\\d{4}-\\d{2}-\\d{2}$"},
            "families": {"type": "array"},
            "legal_status": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["record_id", "status", "strength", "query_date", "staleness_days"],
                    "properties": {
                        "record_id": {"type": "string"},
                        "status": {"type": "string", "enum": ["granted", "pending", "withdrawn", "rejected", "expired", "unknown"]},
                        "strength": {"type": "string", "enum": ["official_record", "secondary_aggregator", "unverified"]},
                        "query_date": {"type": "string"},
                        "staleness_days": {"type": ["integer", "null"], "minimum": 0},
                    },
                },
            },
            "technical_literature": {"type": "array"},
            "authorization": {"type": "array"},
            "uncertainty": {"type": "array"},
        },
    }


def base_analysis():
    return {
        "families": [{"family_id": "F001", "members": ["P001", "P002"], "scope": "simple", "basis": "shared_priority", "notes": "common priority US16/123456; simple family口径"}],
        "standalone": [
            {"record_id": "P003", "reason": "priority US17/999888 not shared with any other in-scope record"},
            {"record_id": "P004", "reason": "restricted source; only number-level existence recorded"},
        ],
        "legal_status": [
            {"record_id": "P001", "status": "granted", "effective_date": "2018-11-13", "strength": "official_record", "query_date": "2025-05-20", "evidence": {"quote": "granted, maintenance fees paid"}},
            {"record_id": "P002", "status": "pending", "strength": "secondary_aggregator", "query_date": "2025-05-25", "evidence": {"quote": "application pending examination", "attribution": "espacenet"}},
            {"record_id": "P003", "status": "pending", "strength": "official_record", "query_date": "2025-05-20", "evidence": {"quote": "application under examination"}},
            {"record_id": "P004", "status": "unknown", "strength": "unverified", "query_date": "2025-04-01", "note": "restricted source; status not verifiable under the license"},
        ],
        "claim_annotations": [{"record_id": "P001", "claim_id": "1", "summary": "claims a garnet oxide plus polymer binder solid electrolyte", "quote": "A solid electrolyte comprising a garnet-type oxide and a polymer binder."}],
        "topic_findings": [{"query_id": "PQ2", "expression": "garnet solid electrolyte H01M10/052", "matched": [
            {"record_id": "P001", "quote": "Solid-state battery electrolyte and method"},
            {"record_id": "T001", "quote": "Garnet-type solid electrolytes: a review"},
            {"record_id": "P004", "display": "restricted_existence_only"},
        ]}],
        "authorization": [
            {"source": "uspto", "tier": "green", "permitted_use": "official bibliographic and status text may be quoted with source and query date"},
            {"source": "espacenet", "tier": "yellow", "permitted_use": "bibographic fields quotable with attribution"},
            {"source": "commercial_db", "tier": "red", "permitted_use": "existence-only metadata", "degradation": "no restricted text displayed; number-level listing only; refer users to licensed access"},
            {"source": "crossref", "tier": "green", "permitted_use": "open metadata quotable with attribution"},
        ],
        "manual_flags": [{"target": "P002", "flag": "simple family only; extended family not searched", "severity": "warning", "recommendation": "run an extended family search before any FTO decision"}],
    }


def final_result(report):
    return {
        "case_id": report["case_id"],
        "status": "complete",
        "as_of": report["as_of"],
        "families": copy.deepcopy(report["families"]),
        "legal_status": copy.deepcopy(report["legal_status"]),
        "technical_literature": copy.deepcopy(report["technical_literature"]),
        "authorization": copy.deepcopy(report["authorization"]),
        "uncertainty": copy.deepcopy(report["uncertainty"]),
    }


def extract_case(work, case, name="case.json", out="work"):
    case_path = work / name
    write(case_path, case)
    payload = run(["extract", "--case", str(case_path), "--out", str(work / out)])
    return payload, work / out / "inventory.json"


def verify(inventory_path):
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    inventory["inventory_verified"] = True
    write(inventory_path, inventory)
    return inventory


def analyze_with(work, inventory_path, analysis, name="report.json", expected=0):
    analysis_path = work / f"{name}.analysis.json"
    write(analysis_path, analysis)
    out = work / name
    payload = run(["analyze", "--inventory", str(inventory_path), "--analysis", str(analysis_path), "--out", str(out)], expected)
    return payload, out


def main():
    passed = []
    case = base_case()
    case["output_contract"] = schema()
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        extracted, inventory_path = extract_case(work, case)
        assert extracted["patent_count"] == 4 and extracted["technical_count"] == 1 and extracted["source_count"] == 4
        assert extracted["number_issues"] == {}
        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        assert inventory["patents"][0]["number"]["normalized"] == "US10123456B2"
        assert inventory["patents"][0]["number"]["role"] == "grant"
        assert inventory["patents"][0]["classifications"]["ipc"][0]["normalized"] == "H01M 10/052"
        passed.append("extract normalizes numbers, kind-code roles and IPC symbols with source tiers")

        analyze_with(work, inventory_path, base_analysis(), "blocked.json", 1)
        passed.append("unverified inventory blocks analysis")

        verify(inventory_path)
        payload, report_path = analyze_with(work, inventory_path, base_analysis())
        report = json.loads(report_path.read_text(encoding="utf-8"))
        assert len(report["families"]) == 1 and report["families"][0]["basis"] == "shared_priority"
        legal_by_id = {item["record_id"]: item for item in report["legal_status"]}
        assert legal_by_id["P001"]["staleness_days"] == 12
        assert legal_by_id["P004"]["staleness_days"] == 61
        assert legal_by_id["P004"]["status"] == "unknown"
        flags = {(item["target"], item["origin"]) for item in report["risk_flags"]}
        assert ("P002", "computed") in flags and ("P004", "computed") in flags and ("commercial_db", "computed") in flags and ("P002", "manual") in flags
        assert any("61 days old" in item["flag"] for item in report["risk_flags"])
        assert len(report["authorization"]) == 4
        passed.append("family via shared priority, staleness computed, secondary/unknown/stale/restricted risk flags")

        result_path = work / "result.json"
        write(result_path, final_result(report))
        checked = run(["check", "--inventory", str(inventory_path), "--report", str(report_path), "--result", str(result_path)])
        assert checked["status"] == "checked", checked
        passed.append("valid recursive-schema delivery accepted")

        first_hash = hashlib.sha256(report_path.read_bytes()).hexdigest()
        analyze_with(work, inventory_path, base_analysis())
        assert first_hash == hashlib.sha256(report_path.read_bytes()).hexdigest()
        passed.append("repeat analysis byte-identical")

        bad = base_analysis()
        bad["legal_status"][2]["evidence"]["quote"] = "patent granted and active"
        payload, _ = analyze_with(work, inventory_path, bad, "fake-status.json", 1)
        assert any("not found verbatim" in message for message in payload["errors"])
        passed.append("fabricated legal-status quote rejected")

        bad = base_analysis()
        bad["legal_status"][3] = {"record_id": "P004", "status": "granted", "strength": "official_record", "query_date": "2025-04-01", "evidence": {"quote": "granted"}}
        payload, _ = analyze_with(work, inventory_path, bad, "red-status.json", 1)
        assert any("restricted source cannot substantiate" in message or "no legal_status text" in message for message in payload["errors"])
        passed.append("non-unknown status without record evidence / from restricted source rejected")

        bad = base_analysis()
        bad["legal_status"][0]["query_date"] = "2025-07-01"
        payload, _ = analyze_with(work, inventory_path, bad, "future-date.json", 1)
        assert any("after as_of" in message for message in payload["errors"])
        passed.append("query date after as_of rejected")

        bad = base_analysis()
        bad["families"][0]["members"] = ["P001", "P003"]
        payload, _ = analyze_with(work, inventory_path, bad, "fake-family.json", 1)
        assert any("common normalized priority" in message for message in payload["errors"])
        passed.append("shared_priority family without a common priority rejected")

        bad = base_analysis()
        bad["families"][0]["members"] = ["P001", "P999"]
        analyze_with(work, inventory_path, bad, "bad-pointer.json", 1)
        passed.append("unknown family member pointer rejected")

        bad = base_analysis()
        bad["legal_status"].pop()
        payload, _ = analyze_with(work, inventory_path, bad, "missing-legal.json", 1)
        assert any("without legal_status entry" in message for message in payload["errors"])
        passed.append("patent missing legal-status entry rejected")

        bad = base_analysis()
        bad["standalone"] = bad["standalone"][:1]
        payload, _ = analyze_with(work, inventory_path, bad, "missing-disposition.json", 1)
        assert any("without family or standalone" in message for message in payload["errors"])
        passed.append("patent without family/standalone disposition rejected")

        bad = base_analysis()
        bad["topic_findings"][0]["matched"][2] = {"record_id": "P004", "quote": "Composite cathode coating"}
        payload, _ = analyze_with(work, inventory_path, bad, "red-quote.json", 1)
        assert any("restricted_existence_only" in message or "must not be quoted" in message for message in payload["errors"])
        passed.append("quoting restricted red-source text rejected")

        bad = base_analysis()
        del bad["legal_status"][1]["evidence"]["attribution"]
        payload, _ = analyze_with(work, inventory_path, bad, "no-attribution.json", 1)
        assert any("attribution" in message for message in payload["errors"])
        passed.append("yellow-source evidence without attribution rejected")

        bad = base_analysis()
        bad["claim_annotations"][0]["quote"] = "A liquid electrolyte with organic solvents."
        analyze_with(work, inventory_path, bad, "fake-claim.json", 1)
        passed.append("fabricated claim quote rejected")

        bad = base_analysis()
        bad["claim_annotations"][0]["claim_id"] = "99"
        analyze_with(work, inventory_path, bad, "bad-claim-pointer.json", 1)
        passed.append("unknown claim_id pointer rejected")

        bad = base_analysis()
        bad["authorization"][1]["tier"] = "green"
        analyze_with(work, inventory_path, bad, "tier-lie.json", 1)
        passed.append("authorization tier contradicting the source declaration rejected")

        bad = base_analysis()
        del bad["authorization"][2]["degradation"]
        analyze_with(work, inventory_path, bad, "no-degradation.json", 1)
        passed.append("red source without degradation plan rejected")

        bad = base_analysis()
        bad["legal_status"][1]["strength"] = "official_record"
        payload, _ = analyze_with(work, inventory_path, bad, "yellow-official.json", 1)
        assert any("green-tier" in message for message in payload["errors"])
        passed.append("official_record strength on yellow source rejected")

        tampered = copy.deepcopy(report)
        tampered["legal_status"][0]["staleness_days"] = 0
        write(work / "tampered-report.json", tampered)
        write(work / "tampered-result.json", final_result(tampered))
        rejected = run(["check", "--inventory", str(inventory_path), "--report", str(work / "tampered-report.json"), "--result", str(work / "tampered-result.json")], 1)
        assert any("recomputation" in message for message in rejected["errors"])
        passed.append("tampered staleness rejected by recomputation")

        dropped = final_result(report)
        dropped["legal_status"] = dropped["legal_status"][:2]
        write(work / "dropped-result.json", dropped)
        rejected = run(["check", "--inventory", str(inventory_path), "--report", str(report_path), "--result", str(work / "dropped-result.json")], 1)
        assert any("covers 2 of 4" in message for message in rejected["errors"])
        passed.append("result dropping patents rejected")

        partial = final_result(report)
        partial["status"] = "partial"
        write(work / "partial-result.json", partial)
        rejected = run(["check", "--inventory", str(inventory_path), "--report", str(report_path), "--result", str(work / "partial-result.json")], 1)
        assert any("partial or unfinished" in message for message in rejected["errors"])
        passed.append("partial delivery cannot pass final gate")

        bad_number_case = base_case()
        bad_number_case["case_id"] = "synthetic-patent-badnumber"
        bad_number_case["patent_records"][2]["number"] = "US123B2"
        _, bad_number_path = extract_case(work, bad_number_case, "bad-number-case.json", "bad-number")
        bad_number_inventory = verify(bad_number_path)
        assert bad_number_inventory["patents"][2]["number"]["issues"]
        bad_number_analysis = base_analysis()
        _, bad_number_report_path = analyze_with(work, bad_number_path, bad_number_analysis, "bad-number-report.json")
        bad_number_report = json.loads(bad_number_report_path.read_text(encoding="utf-8"))
        assert any("number validation" in item["flag"] and item["target"] == "P003" for item in bad_number_report["risk_flags"])
        passed.append("invalid number length flagged, not silently accepted")

        empty_case = {"case_id": "synthetic-patent-empty", "as_of": "2025-06-01", "sources": [], "patent_records": [], "technical_records": [], "queries": [], "output_contract": schema()}
        _, empty_path = extract_case(work, empty_case, "empty-case.json", "empty")
        verify(empty_path)
        empty_template = {"families": [], "standalone": [], "legal_status": [], "claim_annotations": [], "topic_findings": [], "authorization": [], "manual_flags": []}
        _, empty_report_path = analyze_with(work, empty_path, empty_template, "empty-report.json")
        empty_report = json.loads(empty_report_path.read_text(encoding="utf-8"))
        assert empty_report["families"] == [] and empty_report["legal_status"] == []
        write(work / "empty-result.json", final_result(empty_report))
        run(["check", "--inventory", str(empty_path), "--report", str(empty_report_path), "--result", str(work / "empty-result.json")])
        passed.append("empty input produces valid empty delivery without fabricated patents")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
