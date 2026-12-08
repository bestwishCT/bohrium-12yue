#!/usr/bin/env python3
"""Synthetic regression for the coverage and gap analysis skill (1.4).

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
SCRIPT = ROOT.parent / "submission/scripts/coverage.py"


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
        "case_id": "synthetic-coverage-001",
        "research_question": "Which studies cover perovskite stability mitigation?",
        "denominator_policy": {"exclude_retracted": True, "exclude_unavailable": False},
        "reference_set": [
            {"ref_id": "REF1", "title": "Perovskite stability under humidity", "doi": "10.1000/ref.001", "year": 2021, "authors": ["Wei Zhang"], "status": "active", "inclusion_reason": "cited by the target review as core evidence"},
            {"ref_id": "REF2", "title": "Additive engineering for perovskite films", "doi": "10.1000/ref.002", "year": 2022, "authors": ["Na Li"], "status": "active", "inclusion_reason": "cited by the target review as core evidence"},
            {"ref_id": "REF3", "title": "Encapsulation strategies for perovskite modules", "year": 2020, "authors": ["Maria Gomez"], "status": "active", "inclusion_reason": "expert checklist item on encapsulation"},
            {"ref_id": "REF4", "title": "Retracted: perovskite efficiency claims", "doi": "10.1000/ref.004", "year": 2019, "authors": ["John Doe"], "status": "retracted", "inclusion_reason": "historically cited; retraction notice published"},
            {"ref_id": "REF5", "title": "Long-term outdoor perovskite testing", "doi": "10.1000/ref.005", "year": 2024, "authors": ["Ana Souza"], "status": "active", "inclusion_reason": "guideline-recommended outdoor study"},
        ],
        "search_runs": [
            {"run_id": "Q1", "phase": "baseline", "source": "crossref", "query": "perovskite stability", "fields": ["title", "abstract"], "time_window": {"start": 2019, "end": 2023}, "records": [
                {"title": "Perovskite stability under humidity", "doi": "10.1000/ref.001", "year": 2021, "authors": ["Wei Zhang"]},
                {"title": "Additive engineering for perovskite films", "doi": "10.1000/ref.002", "year": 2022, "authors": ["Na Li"]},
            ]},
            {"run_id": "Q2", "phase": "baseline", "source": "europepmc", "query": "perovskite humidity", "fields": ["title"], "time_window": {"start": 2019, "end": 2023}, "records": []},
            {"run_id": "Q3", "phase": "supplement", "source": "crossref", "query": "perovskite encapsulation module", "fields": ["title", "abstract"], "time_window": {"start": 2019, "end": 2025}, "records": [
                {"title": "Encapsulation strategies for perovskite modules", "year": 2020, "authors": ["Maria Gomez"]},
            ]},
        ],
    }


def schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["case_id", "status", "denominator", "coverage", "per_reference", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "denominator": {"type": "object", "required": ["reference_total", "eligible", "reference_hash"]},
            "coverage": {
                "type": "object",
                "required": ["hit_count", "miss_count", "coverage_rate"],
                "properties": {
                    "hit_count": {"type": "integer", "minimum": 0},
                    "miss_count": {"type": "integer", "minimum": 0},
                    "coverage_rate": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
                },
            },
            "per_reference": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["ref_id", "status"],
                    "properties": {
                        "ref_id": {"type": "string"},
                        "status": {"type": "string", "enum": ["hit", "miss", "excluded"]},
                    },
                },
            },
            "uncertainty": {"type": "array"},
        },
    }


def base_hits():
    return {
        "entries": [
            {"ref_id": "REF1", "status": "hit", "matched": {"run_id": "Q1", "record_id": "Q1#001", "method": "doi_exact"}, "miss": None, "exclusion_reason": ""},
            {"ref_id": "REF2", "status": "hit", "matched": {"run_id": "Q1", "record_id": "Q1#002", "method": "doi_exact"}, "miss": None, "exclusion_reason": ""},
            {"ref_id": "REF3", "status": "hit", "matched": {"run_id": "Q3", "record_id": "Q3#001", "method": "title_author_year"}, "miss": None, "exclusion_reason": ""},
            {"ref_id": "REF4", "status": "excluded", "matched": None, "miss": None, "exclusion_reason": "retracted record; excluded per declared denominator policy, still listed"},
            {"ref_id": "REF5", "status": "miss", "matched": None, "exclusion_reason": "", "miss": {
                "category": "time_window",
                "examined_runs": ["Q1", "Q2"],
                "evidence": [{"run_id": "Q1", "aspect": "time_window", "quote": "\"end\": 2023"}],
                "explanation": "REF5 was published in 2024, after the baseline window end 2023 of Q1 and Q2; the window truncation caused the miss",
            }},
        ],
        "stop_rule": {"reason": "one targeted supplement per miss category; residual REF5 needs a window extension beyond the query budget", "residual_miss_count": 1},
    }


def final_result(coverage):
    return {
        "case_id": coverage["case_id"],
        "status": "complete",
        "denominator": copy.deepcopy(coverage["denominator"]),
        "coverage": copy.deepcopy(coverage["coverage"]),
        "per_reference": copy.deepcopy(coverage["per_reference"]),
        "uncertainty": copy.deepcopy(coverage["uncertainty"]),
    }


def assess_with(work, inventory_path, hits, name="coverage.json", expected=0):
    hits_path = work / f"{name}.hits.json"
    write(hits_path, hits)
    out = work / name
    payload = run(["assess", "--inventory", str(inventory_path), "--hits", str(hits_path), "--out", str(out)], expected)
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
        assert extracted["reference_count"] == 5 and extracted["run_count"] == 3
        assert len(extracted["reference_hash"]) == 64
        inventory_path = work / "inventory.json"
        passed.append("extract freezes reference set (hash) and inventories 3 runs")

        assess_with(work, inventory_path, base_hits(), "blocked.json", 1)
        passed.append("unverified inventory blocks assessment")

        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        inventory["inventory_verified"] = True
        write(inventory_path, inventory)
        payload, coverage_path = assess_with(work, inventory_path, base_hits())
        coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
        assert coverage["denominator"]["reference_total"] == 5
        assert coverage["denominator"]["eligible"] == 4
        assert coverage["denominator"]["excluded_refs"] == ["REF4"]
        assert coverage["coverage"] == {"hit_count": 3, "miss_count": 1, "coverage_rate": 0.75, "miss_rate": 0.25}
        assert coverage["miss_categories"] == {"time_window": 1}
        assert coverage["supplement"]["new_hits"] == ["REF3"]
        assert coverage["supplement"]["no_gain_runs"] == []
        passed.append("coverage 3/4 with policy exclusion, miss attribution and supplement marginal gain")

        result_path = work / "result.json"
        write(result_path, final_result(coverage))
        checked = run(["check", "--inventory", str(inventory_path), "--coverage", str(coverage_path), "--result", str(result_path)])
        assert checked["status"] == "checked", checked
        passed.append("valid recursive-schema delivery accepted")

        first_hash = hashlib.sha256(coverage_path.read_bytes()).hexdigest()
        assess_with(work, inventory_path, base_hits())
        assert first_hash == hashlib.sha256(coverage_path.read_bytes()).hexdigest()
        passed.append("repeat assessment byte-identical")

        bad = base_hits()
        bad["entries"][4] = {"ref_id": "REF5", "status": "hit", "matched": {"run_id": "Q1", "record_id": "Q1#001", "method": "doi_exact"}, "miss": None, "exclusion_reason": ""}
        bad["stop_rule"]["residual_miss_count"] = 0
        payload, _ = assess_with(work, inventory_path, bad, "fake-hit.json", 1)
        assert any("does not verify" in message for message in payload["errors"])
        passed.append("fabricated DOI hit rejected by mechanical re-verification")

        bad = base_hits()
        bad["entries"][2]["matched"] = {"run_id": "Q3", "record_id": "Q3#001", "method": "manual", "notes": "same study", "evidence": [{"side": "reference", "quote": "Encapsulation strategies"}, {"side": "record", "quote": "This record sentence is fabricated"}]}
        payload, _ = assess_with(work, inventory_path, bad, "fake-manual.json", 1)
        assert any("not found verbatim" in message for message in payload["errors"])
        passed.append("fabricated manual-hit evidence rejected")

        bad = base_hits()
        bad["entries"][4]["miss"]["evidence"] = []
        assess_with(work, inventory_path, bad, "no-evidence.json", 1)
        passed.append("miss without query/field/window evidence rejected")

        bad = base_hits()
        bad["entries"][4]["miss"]["examined_runs"] = ["Q9"]
        assess_with(work, inventory_path, bad, "bad-run.json", 1)
        passed.append("unknown run pointer in miss attribution rejected")

        bad = base_hits()
        bad["entries"].pop()
        payload, _ = assess_with(work, inventory_path, bad, "missing-ref.json", 1)
        assert any("missing from hit matrix" in message for message in payload["errors"])
        passed.append("reference item omitted from hit matrix rejected")

        bad = base_hits()
        bad["entries"][0] = {"ref_id": "REF1", "status": "excluded", "matched": None, "miss": None, "exclusion_reason": "looks irrelevant"}
        assess_with(work, inventory_path, bad, "bad-exclusion.json", 1)
        passed.append("active reference cannot be excluded from the denominator")

        bad = base_hits()
        bad["entries"][1] = {"ref_id": "REF2", "status": "miss", "matched": None, "exclusion_reason": "", "miss": {"category": "time_window", "examined_runs": ["Q1"], "evidence": [{"run_id": "Q1", "aspect": "time_window", "quote": "\"end\": 2023"}], "explanation": "claimed window truncation"}}
        bad["stop_rule"]["residual_miss_count"] = 2
        payload, _ = assess_with(work, inventory_path, bad, "contradiction.json", 1)
        assert any("contradicts the declared windows" in message for message in payload["errors"])
        passed.append("time_window attribution contradicted by actual windows rejected")

        bad = base_hits()
        bad["stop_rule"]["residual_miss_count"] = 0
        assess_with(work, inventory_path, bad, "bad-stop.json", 1)
        passed.append("stop_rule residual count mismatch rejected")

        bad = base_hits()
        bad["entries"][4]["miss"] = {"category": "identifier_anomaly", "examined_runs": ["Q1"], "evidence": [{"aspect": "reference", "quote": "10.1000/ref.005"}], "explanation": "reference DOI resolves to a different landing object in the source"}
        _, anomaly_path = assess_with(work, inventory_path, bad, "anomaly.json")
        anomaly = json.loads(anomaly_path.read_text(encoding="utf-8"))
        assert anomaly["miss_categories"] == {"identifier_anomaly": 1}
        passed.append("identifier_anomaly attribution with reference-side verbatim evidence accepted")

        no_gain_case = base_case()
        no_gain_case["search_runs"].append({"run_id": "Q4", "phase": "supplement", "source": "crossref", "query": "perovskite stability synonyms", "fields": ["title"], "time_window": {"start": 2019, "end": 2023}, "records": [{"title": "Perovskite stability under humidity", "doi": "10.1000/ref.001", "year": 2021, "authors": ["Wei Zhang"]}]})
        write(work / "no-gain-case.json", no_gain_case)
        run(["extract", "--case", str(work / "no-gain-case.json"), "--out", str(work / "no-gain")])
        no_gain_inventory_path = work / "no-gain/inventory.json"
        no_gain_inventory = json.loads(no_gain_inventory_path.read_text(encoding="utf-8"))
        no_gain_inventory["inventory_verified"] = True
        write(no_gain_inventory_path, no_gain_inventory)
        _, no_gain_path = assess_with(work, no_gain_inventory_path, base_hits(), "no-gain-coverage.json")
        no_gain = json.loads(no_gain_path.read_text(encoding="utf-8"))
        assert no_gain["supplement"]["no_gain_runs"] == ["Q4"]
        assert any("zero marginal gain" in note for note in no_gain["uncertainty"])
        passed.append("supplement with zero new hits flagged as no-gain, not as reduced misses")

        tampered = copy.deepcopy(coverage)
        tampered["coverage"]["coverage_rate"] = 1.0
        write(work / "tampered-coverage.json", tampered)
        write(work / "tampered-result.json", final_result(tampered))
        rejected = run(["check", "--inventory", str(inventory_path), "--coverage", str(work / "tampered-coverage.json"), "--result", str(work / "tampered-result.json")], 1)
        assert any("recomputation" in message for message in rejected["errors"])
        passed.append("inflated coverage rate rejected by recomputation")

        dropped = final_result(coverage)
        dropped["per_reference"] = dropped["per_reference"][:3]
        write(work / "dropped-result.json", dropped)
        rejected = run(["check", "--inventory", str(inventory_path), "--coverage", str(coverage_path), "--result", str(work / "dropped-result.json")], 1)
        assert any("covers 3 of 5" in message for message in rejected["errors"])
        passed.append("result dropping reference items rejected")

        partial = final_result(coverage)
        partial["status"] = "partial"
        write(work / "partial-result.json", partial)
        rejected = run(["check", "--inventory", str(inventory_path), "--coverage", str(coverage_path), "--result", str(work / "partial-result.json")], 1)
        assert any("partial or unfinished" in message for message in rejected["errors"])
        passed.append("partial delivery cannot pass final gate")

        empty_case = {"case_id": "synthetic-coverage-empty", "reference_set": [], "search_runs": [], "output_contract": schema()}
        write(work / "empty-case.json", empty_case)
        run(["extract", "--case", str(work / "empty-case.json"), "--out", str(work / "empty")])
        empty_inventory_path = work / "empty/inventory.json"
        empty_inventory = json.loads(empty_inventory_path.read_text(encoding="utf-8"))
        empty_inventory["inventory_verified"] = True
        write(empty_inventory_path, empty_inventory)
        empty_hits = {"entries": [], "stop_rule": {"reason": "no reference items provided", "residual_miss_count": 0}}
        _, empty_coverage_path = assess_with(work, empty_inventory_path, empty_hits, "empty-coverage.json")
        empty_coverage = json.loads(empty_coverage_path.read_text(encoding="utf-8"))
        assert empty_coverage["coverage"]["coverage_rate"] is None
        assert any("zero" in note for note in empty_coverage["uncertainty"])
        write(work / "empty-result.json", final_result(empty_coverage))
        run(["check", "--inventory", str(empty_inventory_path), "--coverage", str(empty_coverage_path), "--result", str(work / "empty-result.json")])
        passed.append("empty reference set: coverage null (not 100%), valid empty delivery")

        bad_case = base_case()
        bad_case["search_runs"][0]["time_window"] = {"start": 2025, "end": 2019}
        write(work / "bad-window-case.json", bad_case)
        run(["extract", "--case", str(work / "bad-window-case.json"), "--out", str(work / "bad-window")], 2)
        passed.append("inverted run time window rejected at extract")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
