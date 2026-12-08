#!/usr/bin/env python3
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/screening.py"


def load_module():
    spec = importlib.util.spec_from_file_location("screening", SCRIPT)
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
        "additionalProperties": False,
        "required": ["case_id", "status", "ranked_records", "primary_records", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "ranked_records": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["record_id", "decision", "rationale", "evidence"],
                    "properties": {
                        "record_id": {"type": "string"},
                        "decision": {"type": "string", "enum": ["keep", "pending", "exclude"]},
                        "rationale": {"type": "string", "minLength": 1},
                        "evidence": {
                            "type": "array",
                            "minItems": 1,
                            "items": {
                                "type": "object",
                                "required": ["source_path", "quote"],
                                "properties": {
                                    "source_path": {"type": "string", "minLength": 1},
                                    "quote": {"type": "string", "minLength": 1},
                                },
                            },
                        },
                    },
                },
            },
            "primary_records": {"type": "array", "items": {"type": "string"}},
            "uncertainty": {"type": "array"},
        },
    }


def final_result(ranked):
    return {
        "case_id": ranked["case_id"],
        "status": "complete",
        "ranked_records": copy.deepcopy(ranked["ranked_records"]),
        "primary_records": list(ranked["primary_records"]),
        "uncertainty": copy.deepcopy(ranked["uncertainty"]),
    }


def main():
    module = load_module()
    base_case = json.loads((ROOT / "case.json").read_text(encoding="utf-8"))
    base_case["output_contract"] = schema()
    base_decisions = json.loads((ROOT / "decisions.json").read_text(encoding="utf-8"))
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        case_path = work / "case.json"
        write(case_path, base_case)
        decisions_path = work / "decisions.json"
        write(decisions_path, base_decisions)
        extracted = run(["extract", "--case", str(case_path), "--out", str(work)])
        assert extracted["status"] == "extracted" and extracted["candidate_count"] == 5
        inventory_path = work / "inventory.json"
        run(["rank", "--inventory", str(inventory_path), "--decisions", str(decisions_path), "--out", str(work / "blocked.json")], 1)
        passed.append("unverified candidate inventory blocked")

        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        inventory["candidate_selection_verified"] = True
        write(inventory_path, inventory)
        run(["rank", "--inventory", str(inventory_path), "--decisions", str(decisions_path), "--out", str(work / "ranked.json"), "--k", "2"])
        ranked = json.loads((work / "ranked.json").read_text(encoding="utf-8"))
        assert ranked["primary_records"] == ["A", "C"]
        assert ranked["summary"]["decision_count"] == 5
        assert {item["record_id"] for item in ranked["ranked_records"]} == {item["record_id"] for item in base_decisions}
        passed.append("full ranking, duplicate variant exclusion and k=2")

        result_path = work / "result.json"
        write(result_path, final_result(ranked))
        checked = run(["check", "--inventory", str(inventory_path), "--ranked", str(work / "ranked.json"), "--result", str(result_path)])
        assert checked["status"] == "checked", checked
        passed.append("valid recursive-schema delivery accepted")

        empty_result = final_result(ranked)
        empty_result["ranked_records"] = []
        write(work / "empty-result.json", empty_result)
        rejected = run(["check", "--inventory", str(inventory_path), "--ranked", str(work / "ranked.json"), "--result", str(work / "empty-result.json")], 1)
        assert any("covers 0 of 5" in message for message in rejected["errors"]), rejected
        passed.append("empty final result rejected despite valid primary subset")

        missing_quote = final_result(ranked)
        missing_quote["ranked_records"][0]["evidence"] = []
        write(work / "missing-quote.json", missing_quote)
        rejected = run(["check", "--inventory", str(inventory_path), "--ranked", str(work / "ranked.json"), "--result", str(work / "missing-quote.json")], 1)
        assert any("verbatim evidence quote for A" in message or "minItems" in message for message in rejected["errors"]), rejected
        passed.append("missing final evidence rejected")

        nested_bad = final_result(ranked)
        nested_bad["ranked_records"][0]["evidence"][0]["quote"] = 7
        write(work / "nested-bad.json", nested_bad)
        rejected = run(["check", "--inventory", str(inventory_path), "--ranked", str(work / "ranked.json"), "--result", str(work / "nested-bad.json")], 1)
        assert any("expected type string" in message for message in rejected["errors"]), rejected
        passed.append("nested evidence type rejected by JSON Schema")

        partial = final_result(ranked)
        partial["status"] = "partial"
        write(work / "partial.json", partial)
        rejected = run(["check", "--inventory", str(inventory_path), "--ranked", str(work / "ranked.json"), "--result", str(work / "partial.json")], 1)
        assert any("partial or unfinished" in message for message in rejected["errors"]), rejected
        passed.append("partial delivery cannot pass final gate")

        variant_bad = copy.deepcopy(base_decisions)
        variant_bad[1]["canonical_record_id"] = "C"
        errors, _ = module.validate_decisions(inventory, variant_bad)
        assert any("variant must point to a canonical record" in message for message in errors), errors
        passed.append("variant cannot point at unique record")

        two_canonicals = copy.deepcopy(base_decisions)
        two_canonicals[1]["duplicate_action"] = "canonical"
        two_canonicals[1]["canonical_record_id"] = "A-preprint"
        two_canonicals[1]["decision"] = "keep"
        two_canonicals[1]["exclusion_reason"] = ""
        errors, _ = module.validate_decisions(inventory, two_canonicals)
        assert any("exactly one canonical" in message for message in errors), errors
        passed.append("version group requires exactly one canonical")

        unresolved = copy.deepcopy(base_decisions)
        unresolved[2]["conflict"] = {"status": "unresolved", "affects_decision": False, "notes": "venue metadata differs", "opinion_record_ids": []}
        errors, _ = module.validate_decisions(inventory, unresolved)
        assert not errors, errors
        unresolved[2]["conflict"]["affects_decision"] = True
        errors, _ = module.validate_decisions(inventory, unresolved)
        assert any("must remain pending" in message for message in errors), errors
        passed.append("conflict gate applies only when decision is affected")

        k0_path = work / "ranked-k0.json"
        k0 = run(["rank", "--inventory", str(inventory_path), "--decisions", str(decisions_path), "--out", str(k0_path), "--k", "0"])
        assert k0["summary"]["primary_count"] == 0 and k0["summary"]["requested_k"] == 0
        k0_ranked = json.loads(k0_path.read_text(encoding="utf-8"))
        write(work / "k0-result.json", final_result(k0_ranked))
        run(["check", "--inventory", str(inventory_path), "--ranked", str(k0_path), "--result", str(work / "k0-result.json")])
        run(["rank", "--inventory", str(inventory_path), "--decisions", str(decisions_path), "--out", str(work / "negative-k.json"), "--k", "-1"], 1)
        passed.append("k=0 preserved and negative k rejected")

        tied_decisions = copy.deepcopy(base_decisions)
        tied_decisions[0]["decision"] = "exclude"
        tied_decisions[0]["exclusion_reason"] = "out_of_scope"
        write(work / "ties-decisions.json", tied_decisions)
        run(["rank", "--inventory", str(inventory_path), "--decisions", str(work / "ties-decisions.json"), "--out", str(work / "ties.json")])
        ties = json.loads((work / "ties.json").read_text(encoding="utf-8"))["ties"]
        assert any(set(group["record_ids"]) == {"A", "A-preprint"} for group in ties), ties
        passed.append("variant included in equal-score tie audit")

        first_hash = hashlib.sha256((work / "ranked.json").read_bytes()).hexdigest()
        run(["rank", "--inventory", str(inventory_path), "--decisions", str(decisions_path), "--out", str(work / "ranked.json"), "--k", "2"])
        assert first_hash == hashlib.sha256((work / "ranked.json").read_bytes()).hexdigest()
        passed.append("repeat ranking byte-identical")

        nested_case = dict(base_case)
        nested_case.pop("candidates")
        nested_case["input"] = {"candidates": base_case["candidates"]}
        nested_case["comments"] = [{"title": f"Unrelated comment {index}", "abstract": "Not a candidate"} for index in range(12)]
        write(work / "nested-case.json", nested_case)
        explicit = run(["extract", "--case", str(work / "nested-case.json"), "--candidate-path", "$.input.candidates", "--out", str(work / "explicit")])
        assert explicit["candidate_count"] == 5 and explicit["candidate_source_path"] == "$.input.candidates"
        passed.append("explicit candidate path avoids a larger distractor list")

        empty_case = dict(base_case)
        empty_case["case_id"] = "synthetic-empty-001"
        empty_case["candidates"] = []
        write(work / "empty-case.json", empty_case)
        empty = run(["extract", "--case", str(work / "empty-case.json"), "--out", str(work / "empty")])
        assert empty["candidate_count"] == 0
        empty_inventory_path = work / "empty/inventory.json"
        empty_inventory = json.loads(empty_inventory_path.read_text(encoding="utf-8"))
        empty_inventory["candidate_selection_verified"] = True
        write(empty_inventory_path, empty_inventory)
        run(["rank", "--inventory", str(empty_inventory_path), "--decisions", str(work / "empty/decisions.template.json"), "--out", str(work / "empty/ranked.json")])
        empty_ranked = json.loads((work / "empty/ranked.json").read_text(encoding="utf-8"))
        write(work / "empty/result.json", final_result(empty_ranked))
        run(["check", "--inventory", str(empty_inventory_path), "--ranked", str(work / "empty/ranked.json"), "--result", str(work / "empty/result.json")])
        passed.append("empty input produces valid empty full-coverage delivery")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
