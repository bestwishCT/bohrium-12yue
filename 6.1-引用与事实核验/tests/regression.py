#!/usr/bin/env python3
"""Synthetic positive/negative regression for the citation-and-fact audit skill.

All inputs are local synthetic fixtures, not official case answers.
Run: python3 tests/regression.py  (exit 0 when every group passes)
"""
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/citation_audit.py"


def load_module():
    spec = importlib.util.spec_from_file_location("citation_audit", SCRIPT)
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
        "required": ["case_id", "status", "findings", "coverage", "pending", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "findings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["finding_id", "status", "location"],
                    "properties": {
                        "finding_id": {"type": "string", "minLength": 1},
                        "status": {"type": "string", "enum": ["issue", "needs_recheck", "pass"]},
                        "location": {
                            "type": "object",
                            "required": ["section_id", "quote"],
                            "properties": {
                                "section_id": {"type": "string"},
                                "quote": {"type": "string", "minLength": 1},
                                "locator": {"type": "string"},
                            },
                        },
                        "basis": {"type": "string"},
                        "suggestion": {"type": "string"},
                    },
                },
            },
            "coverage": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["category", "checked"],
                    "properties": {"category": {"type": "string"}, "checked": {"type": "boolean"}},
                },
            },
            "pending": {"type": "array", "items": {"type": "string"}},
            "uncertainty": {"type": "array"},
        },
    }


def final_result(audit):
    return {
        "case_id": audit["case_id"],
        "status": "complete",
        "findings": copy.deepcopy(audit["findings"]),
        "coverage": copy.deepcopy(audit["coverage"]),
        "pending": list(audit["pending_ids"]),
        "uncertainty": ["文献[2]原文未提供，相关判定保持待复核。", "材料未含署名与伦理声明段落，学术规范检查仅覆盖可见内容。"],
    }


def main():
    module = load_module()
    base_case = json.loads((ROOT / "case.json").read_text(encoding="utf-8"))
    base_case["output_contract"] = schema()
    base_adj = json.loads((ROOT / "adjudications.json").read_text(encoding="utf-8"))
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        case_path = work / "case.json"
        write(case_path, base_case)
        adj_path = work / "adjudications.json"
        write(adj_path, base_adj)

        extracted = run(["extract", "--case", str(case_path), "--out", str(work)])
        assert extracted["status"] == "extracted"
        assert extracted["section_count"] == 4 and extracted["citation_instance_count"] == 4
        assert extracted["reference_count"] == 3 and extracted["lint_flag_count"] == 1
        inventory_path = work / "inventory.json"
        first_hash = hashlib.sha256(inventory_path.read_bytes()).hexdigest()
        run(["extract", "--case", str(case_path), "--out", str(work)])
        assert first_hash == hashlib.sha256(inventory_path.read_bytes()).hexdigest()
        passed.append("extract inventory counts and byte-identical repeat run")

        run(["audit", "--inventory", str(inventory_path), "--adjudications", str(adj_path), "--out", str(work / "blocked.json")], 1)
        passed.append("unverified material inventory blocks audit")

        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        inventory["material_selection_verified"] = True
        write(inventory_path, inventory)
        run(["audit", "--inventory", str(inventory_path), "--adjudications", str(work / "findings.template.json"), "--out", str(work / "template.json")], 1)
        passed.append("raw unchecked template cannot be delivered")

        audited = run(["audit", "--inventory", str(inventory_path), "--adjudications", str(adj_path), "--out", str(work / "audit.json")])
        assert audited["audit_status"] == "complete"
        assert audited["summary"]["finding_count"] == 6 and audited["summary"]["issue_count"] == 4
        assert audited["summary"]["needs_recheck_count"] == 1 and audited["summary"]["pass_count"] == 1
        audit = json.loads((work / "audit.json").read_text(encoding="utf-8"))
        passed.append("full adjudication: 4 citation instances, six-category coverage, lint confirmed")

        result_path = work / "result.json"
        write(result_path, final_result(audit))
        checked = run(["check", "--inventory", str(inventory_path), "--audit", str(work / "audit.json"), "--result", str(result_path)])
        assert checked["status"] == "checked", checked
        passed.append("valid recursive-schema delivery accepted")

        empty_result = final_result(audit)
        empty_result["findings"] = []
        write(work / "empty-result.json", empty_result)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(work / "audit.json"), "--result", str(work / "empty-result.json")], 1)
        assert any("missing audit finding" in message for message in rejected["errors"]), rejected
        passed.append("empty final findings rejected despite valid schema shape")

        fabricated = copy.deepcopy(base_adj)
        fabricated["findings"][2]["location"]["quote"] = "该药物在所有人群中均有效且无任何副作用。"
        errors, _ = module.validate_findings(inventory, fabricated)
        assert any("location.quote not found verbatim" in message for message in errors), errors
        passed.append("fabricated manuscript quote rejected at audit")

        fabricated_result = final_result(audit)
        fabricated_result["findings"][2]["location"]["quote"] = "该药物在所有人群中均有效且无任何副作用。"
        write(work / "fabricated-result.json", fabricated_result)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(work / "audit.json"), "--result", str(work / "fabricated-result.json")], 1)
        assert any("not verbatim in manuscript" in message for message in rejected["errors"]), rejected
        passed.append("fabricated quote rejected again at final gate")

        fake_source = copy.deepcopy(base_adj)
        fake_source["findings"][0]["citation_support"]["source_quote"] = "the primary endpoint was met in 99% of patients"
        errors, _ = module.validate_findings(inventory, fake_source)
        assert any("source_quote not found verbatim in cited source" in message for message in errors), errors
        passed.append("fabricated cited-source quote rejected")

        overclaim = copy.deepcopy(base_adj)
        overclaim["findings"][1]["status"] = "issue"
        overclaim["findings"][1]["verdict"] = "error"
        overclaim["findings"][1]["citation_support"]["support_level"] = "not_supported"
        overclaim["findings"][1]["citation_support"]["source_quote"] = "drug A failed everywhere"
        errors, _ = module.validate_findings(inventory, overclaim)
        assert any("source text unavailable" in message and "needs_recheck" in message for message in errors), errors
        assert any("support_level must be cannot_determine" in message for message in errors), errors
        passed.append("unavailable source cannot be asserted as error; must stay 待复核")

        dangling_pass = copy.deepcopy(base_adj)
        dangling_pass["findings"][3]["status"] = "pass"
        dangling_pass["findings"][3]["verdict"] = "none"
        dangling_pass["findings"][3]["severity"] = "info"
        errors, _ = module.validate_findings(inventory, dangling_pass)
        assert any("dangling citation" in message or "no reference entry" in message for message in errors), errors
        passed.append("dangling citation marker cannot pass")

        missing_citation = copy.deepcopy(base_adj)
        missing_citation["findings"] = [item for item in missing_citation["findings"] if item["finding_id"] != "F-C003"]
        errors, _ = module.validate_findings(inventory, missing_citation)
        assert any("missing citation adjudications" in message for message in errors), errors
        passed.append("missing citation adjudication rejected (full coverage)")

        missing_category = copy.deepcopy(base_adj)
        missing_category["coverage"] = [entry for entry in missing_category["coverage"] if entry["category"] != "academic_norms"]
        errors, _ = module.validate_findings(inventory, missing_category)
        assert any("missing coverage category: academic_norms" in message for message in errors), errors
        passed.append("missing six-category coverage rejected")

        bad_lint = copy.deepcopy(base_adj)
        bad_lint["lint_dispositions"][0]["linked_findings"] = []
        errors, _ = module.validate_findings(inventory, bad_lint)
        assert any("confirmed lint requires a linked issue finding" in message for message in errors), errors
        passed.append("confirmed numeric lint must link an issue finding")

        no_missing_info = copy.deepcopy(base_adj)
        no_missing_info["findings"][1]["missing_info"] = ""
        errors, _ = module.validate_findings(inventory, no_missing_info)
        assert any("needs_recheck requires missing_info" in message for message in errors), errors
        passed.append("needs_recheck without missing_info rejected")

        weak_pass = copy.deepcopy(base_adj)
        weak_pass["findings"][0]["citation_support"]["support_level"] = "partially_supported"
        errors, _ = module.validate_findings(inventory, weak_pass)
        assert any("citation existence is not citation support" in message for message in errors), errors
        passed.append("partially supported citation cannot be marked pass")

        partial = final_result(audit)
        partial["status"] = "partial"
        write(work / "partial.json", partial)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(work / "audit.json"), "--result", str(work / "partial.json")], 1)
        assert any("partial or unfinished" in message for message in rejected["errors"]), rejected
        passed.append("partial delivery cannot pass final gate")

        partial_adj = copy.deepcopy(base_adj)
        partial_adj["coverage"][2]["checked"] = False
        partial_adj["coverage"][2]["note"] = "方法设计段落缺失，无法检查。"
        write(work / "partial-adj.json", partial_adj)
        partial_audit = run(["audit", "--inventory", str(inventory_path), "--adjudications", str(work / "partial-adj.json"), "--out", str(work / "partial-audit.json")])
        assert partial_audit["audit_status"] == "partial"
        partial_audit_data = json.loads((work / "partial-audit.json").read_text(encoding="utf-8"))
        write(work / "overclaim-result.json", final_result(partial_audit_data))
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(work / "partial-audit.json"), "--result", str(work / "overclaim-result.json")], 1)
        assert any("result claims complete" in message for message in rejected["errors"]), rejected
        passed.append("complete claim rejected when a category is unchecked")

        nested_bad = final_result(audit)
        nested_bad["findings"][0]["location"]["quote"] = 7
        write(work / "nested-bad.json", nested_bad)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(work / "audit.json"), "--result", str(work / "nested-bad.json")], 1)
        assert any("expected type string" in message for message in rejected["errors"]), rejected
        passed.append("nested location type rejected by JSON Schema")

        nested_case = dict(base_case)
        nested_case.pop("manuscript")
        nested_case["input"] = {"manuscript": base_case["manuscript"]}
        nested_case["background_notes"] = "无关背景材料。" * 800
        write(work / "nested-case.json", nested_case)
        explicit = run(["extract", "--case", str(work / "nested-case.json"), "--material-path", "$.input.manuscript", "--out", str(work / "explicit")])
        assert explicit["section_count"] == 4 and explicit["material_source_path"] == "$.input.manuscript"
        passed.append("explicit material path avoids a larger distractor text")

        empty_case = {"case_id": "synthetic-empty-001", "manuscript": [], "references": [], "output_contract": schema()}
        write(work / "empty-case.json", empty_case)
        empty_extract = run(["extract", "--case", str(work / "empty-case.json"), "--out", str(work / "empty")])
        assert empty_extract["section_count"] == 0 and empty_extract["citation_instance_count"] == 0
        empty_inventory_path = work / "empty/inventory.json"
        empty_inventory = json.loads(empty_inventory_path.read_text(encoding="utf-8"))
        empty_inventory["material_selection_verified"] = True
        write(empty_inventory_path, empty_inventory)
        empty_adj = {
            "findings": [],
            "coverage": [{"category": category, "checked": True, "note": "空输入：无稿件材料，本类检查无对象。", "finding_ids": []} for category in module.CATEGORIES],
            "lint_dispositions": [],
        }
        write(work / "empty/adj.json", empty_adj)
        empty_audit = run(["audit", "--inventory", str(empty_inventory_path), "--adjudications", str(work / "empty/adj.json"), "--out", str(work / "empty/audit.json")])
        assert empty_audit["audit_status"] == "complete"
        empty_audit_data = json.loads((work / "empty/audit.json").read_text(encoding="utf-8"))
        empty_final = final_result(empty_audit_data)
        empty_final["uncertainty"] = ["空输入，未执行任何实质审查。"]
        write(work / "empty/result.json", empty_final)
        run(["check", "--inventory", str(empty_inventory_path), "--audit", str(work / "empty/audit.json"), "--result", str(work / "empty/result.json")])
        passed.append("empty input produces valid empty full-coverage delivery")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
