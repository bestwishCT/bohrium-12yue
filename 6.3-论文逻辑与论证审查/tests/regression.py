#!/usr/bin/env python3
"""Synthetic positive/negative regression for the logic-and-argument audit skill.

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
SCRIPT = ROOT.parent / "submission/scripts/logic_audit.py"


def load_module():
    spec = importlib.util.spec_from_file_location("logic_audit", SCRIPT)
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
        "required": ["case_id", "status", "findings", "claims", "facet_coverage", "category_coverage", "section_review", "pending", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "findings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["finding_id", "status", "facet", "location"],
                    "properties": {
                        "finding_id": {"type": "string", "minLength": 1},
                        "status": {"type": "string", "enum": ["issue", "needs_recheck", "pass"]},
                        "facet": {"type": "string"},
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
            "claims": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["claim_id", "kind", "support_level"],
                    "properties": {
                        "claim_id": {"type": "string"},
                        "kind": {"type": "string", "enum": ["author_claim", "cited_opinion", "hypothesis"]},
                        "support_level": {"type": "string"},
                    },
                },
            },
            "facet_coverage": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["facet", "checked"],
                    "properties": {"facet": {"type": "string"}, "checked": {"type": "boolean"}},
                },
            },
            "category_coverage": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["category", "checked"],
                    "properties": {"category": {"type": "string"}, "checked": {"type": "boolean"}},
                },
            },
            "section_review": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["section_id", "reviewed"],
                    "properties": {"section_id": {"type": "string"}, "reviewed": {"type": "boolean"}},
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
        "claims": copy.deepcopy(audit["claims"]),
        "facet_coverage": copy.deepcopy(audit["facet_coverage"]),
        "category_coverage": copy.deepcopy(audit["category_coverage"]),
        "section_review": copy.deepcopy(audit["section_review"]),
        "pending": list(audit["pending_ids"]),
        "uncertainty": ["文献[1]原文未提供，转述忠实性保持待复核。", "声明段落未提供，规范核查范围受限。"],
    }


def misattribution_finding():
    return {
        "finding_id": "F-X01",
        "facet": "reasoning_chain",
        "category": "argument_chain",
        "logic_type": "attribution_error",
        "status": "issue",
        "verdict": "error",
        "severity": "major",
        "severity_basis": "示意测试：影响转述忠实性。",
        "location": {"section_id": "discussion", "locator": "discussion#sent2", "quote": "有研究认为咖啡因能增强记忆[1]。"},
        "evidence": [{"section_id": "discussion", "quote": "有研究认为咖啡因能增强记忆[1]。"}],
        "basis": "示意测试：假设转述与原文不符。",
        "suggestion": "核对文献[1]原文后更正转述表述，注明出处页码。",
        "missing_info": "",
    }


def register_finding(review, finding_id):
    for entry in review["facet_coverage"]:
        if entry["facet"] == "reasoning_chain":
            entry["finding_ids"].append(finding_id)
    for entry in review["category_coverage"]:
        if entry["category"] == "argument_chain":
            entry["finding_ids"].append(finding_id)


def main():
    module = load_module()
    base_case = json.loads((ROOT / "case.json").read_text(encoding="utf-8"))
    base_case["output_contract"] = schema()
    base_review = json.loads((ROOT / "review.json").read_text(encoding="utf-8"))
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        case_path = work / "case.json"
        write(case_path, base_case)
        review_path = work / "review.json"
        write(review_path, base_review)

        extracted = run(["extract", "--case", str(case_path), "--out", str(work)])
        assert extracted["section_count"] == 5 and extracted["claim_count"] == 6 and extracted["lint_flag_count"] == 4
        inventory_path = work / "inventory.json"
        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        hints = {claim["claim_id"]: claim["kind_hint"] for claim in inventory["claims"]}
        assert hints["K004"] == "cited_opinion" and hints["K006"] == "hypothesis" and hints["K003"] == "author_claim"
        first_hash = hashlib.sha256(inventory_path.read_bytes()).hexdigest()
        run(["extract", "--case", str(case_path), "--out", str(work)])
        assert first_hash == hashlib.sha256(inventory_path.read_bytes()).hexdigest()
        passed.append("extract: claim ledger separates author claims, cited opinions, hypotheses; byte-identical repeat")

        run(["audit", "--inventory", str(inventory_path), "--review", str(review_path), "--out", str(work / "blocked.json")], 1)
        passed.append("unverified material inventory blocks audit")

        inventory["material_selection_verified"] = True
        write(inventory_path, inventory)
        run(["audit", "--inventory", str(inventory_path), "--review", str(work / "logic.template.json"), "--out", str(work / "template.json")], 1)
        passed.append("raw template without adjudication cannot be delivered")

        audited = run(["audit", "--inventory", str(inventory_path), "--review", str(review_path), "--out", str(work / "audit.json")])
        assert audited["audit_status"] == "complete"
        assert audited["summary"]["claim_count"] == 6 and audited["summary"]["issue_count"] == 4
        assert audited["summary"]["unreviewed_sections"] == []
        audit = json.loads((work / "audit.json").read_text(encoding="utf-8"))
        passed.append("full review: 6 claims, 4 logic facets, six categories, all sections reviewed")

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
        passed.append("empty final findings rejected")

        fabricated = copy.deepcopy(base_review)
        fabricated["findings"][0]["location"]["quote"] = "充足睡眠必然提高所有人的认知能力。"
        errors, _, _ = module.validate_logic(inventory, fabricated)
        assert any("location.quote not found verbatim" in message for message in errors), errors
        fabricated_result = final_result(audit)
        fabricated_result["findings"][0]["location"]["quote"] = "充足睡眠必然提高所有人的认知能力。"
        write(work / "fabricated-result.json", fabricated_result)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(work / "audit.json"), "--result", str(work / "fabricated-result.json")], 1)
        assert any("not verbatim in manuscript" in message for message in rejected["errors"]), rejected
        passed.append("fabricated quote rejected at audit and final gate")

        missing_claim = copy.deepcopy(base_review)
        missing_claim["claims"] = [entry for entry in missing_claim["claims"] if entry["claim_id"] != "K005"]
        errors, _, _ = module.validate_logic(inventory, missing_claim)
        assert any("missing claim adjudication: K005" in message for message in errors), errors
        passed.append("missing claim adjudication rejected (full ledger coverage)")

        unlinked = copy.deepcopy(base_review)
        unlinked["claims"][2]["linked_findings"] = []
        errors, _, _ = module.validate_logic(inventory, unlinked)
        assert any("unsupported author_claim must link" in message for message in errors), errors
        passed.append("unsupported author claim must link a finding")

        misattributed = copy.deepcopy(base_review)
        misattributed["findings"].append(misattribution_finding())
        register_finding(misattributed, "F-X01")
        errors, _, _ = module.validate_logic(inventory, misattributed)
        assert any("attribution_check required" in message for message in errors), errors
        guarded = copy.deepcopy(misattributed)
        guarded["findings"][-1]["attribution_check"] = "作者以该转述作为自身论证前提（ endorse ），故仍按作者论证链审查，而非误报他人观点。"
        errors, _, _ = module.validate_logic(inventory, guarded)
        assert not errors, errors
        hypothesis_target = copy.deepcopy(base_review)
        hyp_finding = misattribution_finding()
        hyp_finding["finding_id"] = "F-X02"
        hyp_finding["location"] = {"section_id": "discussion", "locator": "discussion#sent4", "quote": "假设未来研究证实该机制，则可开发相应药物。"}
        hyp_finding["evidence"] = [{"section_id": "discussion", "quote": "假设未来研究证实该机制，则可开发相应药物。"}]
        hypothesis_target["findings"].append(hyp_finding)
        register_finding(hypothesis_target, "F-X02")
        errors, _, _ = module.validate_logic(inventory, hypothesis_target)
        assert any("attribution_check required" in message for message in errors), errors
        passed.append("cited opinion / hypothesis cannot be reported as author defect without attribution_check")

        generic = copy.deepcopy(base_review)
        generic["findings"][0]["suggestion"] = "建议补充论证"
        errors, _, _ = module.validate_logic(inventory, generic)
        assert any("suggestion must be executable" in message for message in errors), errors
        passed.append("generic non-executable suggestion rejected")

        single_section = copy.deepcopy(base_review)
        single_section["findings"][3]["evidence"] = [{"section_id": "methods", "quote": "样本量为 200。"}]
        errors, _, _ = module.validate_logic(inventory, single_section)
        assert any("at least two distinct sections" in message for message in errors), errors
        passed.append("cross-section inconsistency needs evidence from both sections")

        promise_one_section = copy.deepcopy(base_review)
        promise_one_section["findings"][2]["evidence"] = [{"section_id": "introduction", "quote": "本文将验证咖啡因导致认知提升。"}]
        errors, _, _ = module.validate_logic(inventory, promise_one_section)
        assert any("promise section and the delivery section" in message for message in errors), errors
        passed.append("confirmed promise lint needs promise + delivery evidence")

        no_basis = copy.deepcopy(base_review)
        no_basis["findings"][0]["severity_basis"] = ""
        errors, _, _ = module.validate_logic(inventory, no_basis)
        assert any("severity_basis required" in message for message in errors), errors
        passed.append("severity without explainable basis rejected")

        truncated = copy.deepcopy(base_review)
        truncated["section_review"][4]["reviewed"] = False
        truncated["section_review"][4]["note"] = "讨论章节超长被截断，未通读。"
        write(work / "truncated-review.json", truncated)
        truncated_audit = run(["audit", "--inventory", str(inventory_path), "--review", str(work / "truncated-review.json"), "--out", str(work / "truncated-audit.json")])
        assert truncated_audit["audit_status"] == "partial"
        assert truncated_audit["summary"]["unreviewed_sections"] == ["discussion"]
        truncated_audit_data = json.loads((work / "truncated-audit.json").read_text(encoding="utf-8"))
        write(work / "truncated-result.json", final_result(truncated_audit_data))
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(work / "truncated-audit.json"), "--result", str(work / "truncated-result.json")], 1)
        assert any("result claims complete" in message for message in rejected["errors"]), rejected
        passed.append("truncated/unreviewed section blocks complete claim")

        missing_facet = copy.deepcopy(base_review)
        missing_facet["facet_coverage"] = [entry for entry in missing_facet["facet_coverage"] if entry["facet"] != "evidence_support"]
        errors, _, _ = module.validate_logic(inventory, missing_facet)
        assert any("missing facet coverage: evidence_support" in message for message in errors), errors
        missing_category = copy.deepcopy(base_review)
        missing_category["category_coverage"] = [entry for entry in missing_category["category_coverage"] if entry["category"] != "academic_norms"]
        errors, _, _ = module.validate_logic(inventory, missing_category)
        assert any("missing category coverage: academic_norms" in message for message in errors), errors
        passed.append("missing facet or category coverage rejected")

        partial = final_result(audit)
        partial["status"] = "partial"
        write(work / "partial.json", partial)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(work / "audit.json"), "--result", str(work / "partial.json")], 1)
        assert any("partial or unfinished" in message for message in rejected["errors"]), rejected
        passed.append("partial delivery cannot pass final gate")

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
        assert explicit["section_count"] == 5 and explicit["material_source_path"] == "$.input.manuscript"
        passed.append("explicit material path avoids a larger distractor text")

        no_missing_info = copy.deepcopy(base_review)
        no_missing_info["claims"][3]["missing_info"] = ""
        errors, _, _ = module.validate_logic(inventory, no_missing_info)
        assert any("cannot_determine requires missing_info" in message for message in errors), errors
        na_author = copy.deepcopy(base_review)
        na_author["claims"][0]["support_level"] = "not_applicable"
        errors, _, _ = module.validate_logic(inventory, na_author)
        assert any("author_claim cannot be not_applicable" in message for message in errors), errors
        passed.append("cannot_determine needs missing_info; author claim cannot be not_applicable")

        empty_case = {"case_id": "synthetic-empty-001", "manuscript": [], "output_contract": schema()}
        write(work / "empty-case.json", empty_case)
        empty_extract = run(["extract", "--case", str(work / "empty-case.json"), "--out", str(work / "empty")])
        assert empty_extract["section_count"] == 0 and empty_extract["claim_count"] == 0
        empty_inventory_path = work / "empty/inventory.json"
        empty_inventory = json.loads(empty_inventory_path.read_text(encoding="utf-8"))
        empty_inventory["material_selection_verified"] = True
        write(empty_inventory_path, empty_inventory)
        empty_review = {
            "claims": [],
            "findings": [],
            "facet_coverage": [{"facet": facet, "checked": True, "note": "空输入：无稿件材料，本检查面无对象。", "finding_ids": []} for facet in module.FACETS],
            "category_coverage": [{"category": category, "checked": True, "note": "空输入：无稿件材料，本类检查无对象。", "finding_ids": []} for category in module.CATEGORIES],
            "section_review": [],
            "lint_dispositions": [],
        }
        write(work / "empty/review.json", empty_review)
        empty_audit = run(["audit", "--inventory", str(empty_inventory_path), "--review", str(work / "empty/review.json"), "--out", str(work / "empty/audit.json")])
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
