#!/usr/bin/env python3
"""Synthetic positive/negative regression for the methods-and-statistics audit skill.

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
SCRIPT = ROOT.parent / "submission/scripts/methods_stats_audit.py"


def load_module():
    spec = importlib.util.spec_from_file_location("methods_stats_audit", SCRIPT)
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
        "required": ["case_id", "status", "findings", "facet_coverage", "category_coverage", "pending", "uncertainty"],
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
            "pending": {"type": "array", "items": {"type": "string"}},
            "uncertainty": {"type": "array"},
        },
    }


def final_result(audit):
    return {
        "case_id": audit["case_id"],
        "status": "complete",
        "findings": copy.deepcopy(audit["findings"]),
        "facet_coverage": copy.deepcopy(audit["facet_coverage"]),
        "category_coverage": copy.deepcopy(audit["category_coverage"]),
        "pending": list(audit["pending_ids"]),
        "uncertainty": ["样本量估算依据未提供，保持待复核。", "伦理与利益冲突声明段落未提供，规范核查范围受限。"],
    }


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
        assert extracted["section_count"] == 4 and extracted["lint_flag_count"] == 8
        assert len(extracted["lint_kinds"]) == 8
        inventory_path = work / "inventory.json"
        first_hash = hashlib.sha256(inventory_path.read_bytes()).hexdigest()
        run(["extract", "--case", str(case_path), "--out", str(work)])
        assert first_hash == hashlib.sha256(inventory_path.read_bytes()).hexdigest()
        passed.append("extract: 8 statistical red-flag kinds detected, byte-identical repeat")

        run(["audit", "--inventory", str(inventory_path), "--review", str(review_path), "--out", str(work / "blocked.json")], 1)
        passed.append("unverified material inventory blocks audit")

        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        inventory["material_selection_verified"] = True
        write(inventory_path, inventory)
        run(["audit", "--inventory", str(inventory_path), "--review", str(work / "review.template.json"), "--out", str(work / "template.json")], 1)
        passed.append("raw template without findings/coverage cannot be delivered")

        audited = run(["audit", "--inventory", str(inventory_path), "--review", str(review_path), "--out", str(work / "audit.json")])
        assert audited["audit_status"] == "complete"
        assert audited["summary"]["finding_count"] == 8 and audited["summary"]["issue_count"] == 7
        assert audited["summary"]["needs_recheck_count"] == 1
        audit = json.loads((work / "audit.json").read_text(encoding="utf-8"))
        passed.append("full review: five facets, six categories, all 8 lint flags adjudicated")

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
        fabricated["findings"][0]["location"]["quote"] = "肥胖必然导致高血压，无可争议。"
        errors, _ = module.validate_review(inventory, fabricated)
        assert any("location.quote not found verbatim" in message for message in errors), errors
        fabricated_result = final_result(audit)
        fabricated_result["findings"][0]["location"]["quote"] = "肥胖必然导致高血压，无可争议。"
        write(work / "fabricated-result.json", fabricated_result)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(work / "audit.json"), "--result", str(work / "fabricated-result.json")], 1)
        assert any("not verbatim in manuscript" in message for message in rejected["errors"]), rejected
        passed.append("fabricated quote rejected at audit and final gate")

        no_stat_text = copy.deepcopy(base_review)
        no_stat_text["findings"][0]["location"]["quote"] = "本研究分析体重指数与高血压的关系。"
        no_stat_text["findings"][0]["evidence"] = [{"section_id": "abstract", "quote": "本研究分析体重指数与高血压的关系。"}]
        errors, _ = module.validate_review(inventory, no_stat_text)
        assert any("must quote the actual statistical text" in message for message in errors), errors
        passed.append("correlation-causation finding must quote the correlation/causal sentence")

        no_p_text = copy.deepcopy(base_review)
        no_p_text["findings"][2]["location"]["quote"] = "本研究分析体重指数与高血压的关系。"
        no_p_text["findings"][2]["evidence"] = [{"section_id": "abstract", "quote": "本研究分析体重指数与高血压的关系。"}]
        errors, _ = module.validate_review(inventory, no_p_text)
        assert any("must quote the actual statistical text" in message for message in errors), errors
        passed.append("p-value finding must quote the actual p-value text")

        not_reported_as_error = copy.deepcopy(base_review)
        not_reported_as_error["findings"][5]["verdict"] = "error"
        errors, _ = module.validate_review(inventory, not_reported_as_error)
        assert any("'not reported' must not be judged as error" in message for message in errors), errors
        passed.append("missing reporting cannot be judged as factual error")

        no_missing_info = copy.deepcopy(base_review)
        no_missing_info["findings"][6]["missing_info"] = ""
        errors, _ = module.validate_review(inventory, no_missing_info)
        assert any("needs_recheck requires missing_info" in message for message in errors), errors
        passed.append("needs_recheck without missing_info rejected")

        missing_facet = copy.deepcopy(base_review)
        missing_facet["facet_coverage"] = [entry for entry in missing_facet["facet_coverage"] if entry["facet"] != "variable_definition"]
        errors, _ = module.validate_review(inventory, missing_facet)
        assert any("missing facet coverage: variable_definition" in message for message in errors), errors
        missing_category = copy.deepcopy(base_review)
        missing_category["category_coverage"] = [entry for entry in missing_category["category_coverage"] if entry["category"] != "academic_norms"]
        errors, _ = module.validate_review(inventory, missing_category)
        assert any("missing category coverage: academic_norms" in message for message in errors), errors
        passed.append("missing facet or category coverage rejected")

        unlisted = copy.deepcopy(base_review)
        unlisted["facet_coverage"][2]["finding_ids"] = ["F-S03", "F-M01"]
        errors, _ = module.validate_review(inventory, unlisted)
        assert any("not listed in its facet coverage" in message for message in errors), errors
        passed.append("finding must be listed in its facet coverage")

        bad_lint = copy.deepcopy(base_review)
        bad_lint["lint_dispositions"][0]["linked_findings"] = []
        errors, _ = module.validate_review(inventory, bad_lint)
        assert any("confirmed lint requires a linked issue finding" in message for message in errors), errors
        passed.append("confirmed lint must link an issue finding")

        no_rationale = copy.deepcopy(base_review)
        no_rationale["lint_dispositions"][1]["disposition"] = "dismissed"
        no_rationale["lint_dispositions"][1]["rationale"] = ""
        errors, _ = module.validate_review(inventory, no_rationale)
        assert any("rationale required" in message for message in errors), errors
        dismissed = copy.deepcopy(base_review)
        dismissed["lint_dispositions"][1]["disposition"] = "dismissed"
        dismissed["lint_dispositions"][1]["rationale"] = "该句转述既往随机试验证据，并非本文设计推出的因果结论。"
        dismissed["lint_dispositions"][1]["linked_findings"] = []
        errors, _ = module.validate_review(inventory, dismissed)
        assert not errors, errors
        passed.append("dismissed lint needs rationale; reasoned dismissal accepted (false-positive control)")

        partial = final_result(audit)
        partial["status"] = "partial"
        write(work / "partial.json", partial)
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(work / "audit.json"), "--result", str(work / "partial.json")], 1)
        assert any("partial or unfinished" in message for message in rejected["errors"]), rejected
        passed.append("partial delivery cannot pass final gate")

        partial_review = copy.deepcopy(base_review)
        partial_review["facet_coverage"][1]["checked"] = False
        partial_review["facet_coverage"][1]["note"] = "变量定义段落缺失，无法检查。"
        write(work / "partial-review.json", partial_review)
        partial_audit = run(["audit", "--inventory", str(inventory_path), "--review", str(work / "partial-review.json"), "--out", str(work / "partial-audit.json")])
        assert partial_audit["audit_status"] == "partial"
        partial_audit_data = json.loads((work / "partial-audit.json").read_text(encoding="utf-8"))
        write(work / "overclaim-result.json", final_result(partial_audit_data))
        rejected = run(["check", "--inventory", str(inventory_path), "--audit", str(work / "partial-audit.json"), "--result", str(work / "overclaim-result.json")], 1)
        assert any("result claims complete" in message for message in rejected["errors"]), rejected
        passed.append("complete claim rejected when a facet is unchecked")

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

        clean_case = {
            "case_id": "synthetic-clean-001",
            "manuscript": [
                {"section_id": "methods", "title": "方法", "text": "本研究为随机对照试验。样本量估算基于预期效应量 0.5、α = 0.05、把握度 80%。对 12 个结局进行多重比较，采用 Bonferroni 校正。"},
                {"section_id": "results", "title": "结果", "text": "主要结局 p = 0.03，差异显著。次要结局 p = 0.21，差异不显著。"},
            ],
        }
        write(work / "clean-case.json", clean_case)
        clean = run(["extract", "--case", str(work / "clean-case.json"), "--out", str(work / "clean")])
        assert clean["lint_flag_count"] == 0, clean
        passed.append("clean reporting produces zero red flags (no false positives)")

        empty_case = {"case_id": "synthetic-empty-001", "manuscript": [], "output_contract": schema()}
        write(work / "empty-case.json", empty_case)
        empty_extract = run(["extract", "--case", str(work / "empty-case.json"), "--out", str(work / "empty")])
        assert empty_extract["section_count"] == 0 and empty_extract["lint_flag_count"] == 0
        empty_inventory_path = work / "empty/inventory.json"
        empty_inventory = json.loads(empty_inventory_path.read_text(encoding="utf-8"))
        empty_inventory["material_selection_verified"] = True
        write(empty_inventory_path, empty_inventory)
        empty_review = {
            "findings": [],
            "facet_coverage": [{"facet": facet, "checked": True, "note": "空输入：无稿件材料，本检查面无对象。", "finding_ids": []} for facet in module.FACETS],
            "category_coverage": [{"category": category, "checked": True, "note": "空输入：无稿件材料，本类检查无对象。", "finding_ids": []} for category in module.CATEGORIES],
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
