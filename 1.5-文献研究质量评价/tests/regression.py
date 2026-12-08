#!/usr/bin/env python3
"""Synthetic regression for the evidence-anchored quality appraisal skill (1.5).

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
SCRIPT = ROOT.parent / "submission/scripts/appraisal.py"

SECTIONS = [
    {"section_id": "S001", "heading": "Methods", "text": "Participants were randomly allocated using a computer-generated sequence. Allocation was concealed in opaque envelopes. The trial was double-blind: participants and outcome assessors were masked. We planned 120 participants based on 80% power; 118 were enrolled."},
    {"section_id": "S002", "heading": "Results", "text": "The primary outcome was HbA1c change at 24 weeks, measured by certified laboratory assay. Analysis followed intention-to-treat; missing data were handled by multiple imputation. The intervention group improved by 0.8% (95% CI 0.5 to 1.1)."},
    {"section_id": "S003", "heading": "Conclusion", "text": "The intervention improves glycemic control in adults with type 2 diabetes."},
    {"section_id": "S004", "heading": "Limitations", "text": "Adverse events were not systematically collected. Dropout counts per arm were not reported."},
]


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
        "case_id": "synthetic-appraisal-001",
        "study_type": "randomized_trial",
        "document": {"title": "Synthetic trial of intervention X", "sections": copy.deepcopy(SECTIONS)},
    }


def schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["case_id", "status", "study_type", "document_mode", "dimensions", "bias_domains", "overall", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "study_type": {"type": "string"},
            "document_mode": {"type": "string", "enum": ["fulltext", "abstract_only", "empty"]},
            "dimensions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["dimension_id", "judgment", "rationale"],
                    "properties": {
                        "dimension_id": {"type": "string"},
                        "judgment": {"type": "string", "enum": ["supported", "concern", "not_reported", "not_assessable"]},
                        "rationale": {"type": "string", "minLength": 1},
                        "evidence": {"type": "array"},
                    },
                },
            },
            "bias_domains": {"type": "array"},
            "overall": {"type": "object", "required": ["grade", "rule", "counts"], "properties": {"grade": {"type": "string", "enum": ["low", "moderate", "high", "insufficient_evidence"]}}},
            "uncertainty": {"type": "array"},
        },
    }


def dim(dim_id, judgment, quote=None, section="S001", rationale="judged from the cited text", missing_info="", confidence=0.9):
    entry = {"dimension_id": dim_id, "judgment": judgment, "evidence": [{"section_id": section, "quote": quote}] if quote else [], "rationale": rationale, "confidence": confidence}
    if missing_info:
        entry["missing_info"] = missing_info
    return entry


def base_assessment():
    return {
        "study_type": "randomized_trial",
        "study_type_evidence": None,
        "dimensions": [
            dim("design_randomization", "supported", "randomly allocated using a computer-generated sequence"),
            dim("design_blinding", "supported", "participants and outcome assessors were masked"),
            dim("sample_power", "supported", "80% power; 118 were enrolled"),
            dim("outcomes_measurement", "supported", "primary outcome was HbA1c change at 24 weeks", "S002"),
            dim("statistics_analysis", "supported", "Analysis followed intention-to-treat", "S002"),
            dim("reporting_completeness", "concern", "Adverse events were not systematically collected.", "S004", rationale="harms collection absent; dropout counts also unreported"),
            dim("conclusion_support", "supported", "The intervention improves glycemic control", "S003"),
        ],
        "bias_domains": [
            {"domain_id": "selection", "state": "no_sign", "evidence": [{"section_id": "S001", "quote": "Allocation was concealed in opaque envelopes."}], "rationale": "sequence generation and concealment described"},
            {"domain_id": "performance", "state": "no_sign", "evidence": [{"section_id": "S001", "quote": "The trial was double-blind"}], "rationale": "blinding reported"},
            {"domain_id": "detection", "state": "no_sign", "evidence": [{"section_id": "S001", "quote": "outcome assessors were masked"}], "rationale": "assessor blinding reported"},
            {"domain_id": "attrition", "state": "insufficient", "evidence": [], "rationale": "dropout counts per arm not reported; cannot judge attrition"},
            {"domain_id": "reporting", "state": "probable", "evidence": [{"section_id": "S004", "quote": "Adverse events were not systematically collected."}], "rationale": "harms outcome likely under-reported"},
        ],
        "review_flags": [{"target_id": "attrition", "issue": "dropout counts missing", "suggested_action": "request participant flow from authors"}],
    }


def final_result(appraisal):
    return {
        "case_id": appraisal["case_id"],
        "status": "complete",
        "study_type": appraisal["study_type"],
        "document_mode": appraisal["document_mode"],
        "dimensions": copy.deepcopy(appraisal["dimensions"]),
        "bias_domains": copy.deepcopy(appraisal["bias_domains"]),
        "overall": copy.deepcopy(appraisal["overall"]),
        "uncertainty": copy.deepcopy(appraisal["uncertainty"]),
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


def appraise_with(work, inventory_path, assessment, name="appraisal.json", expected=0):
    assessment_path = work / f"{name}.assessment.json"
    write(assessment_path, assessment)
    out = work / name
    payload = run(["appraise", "--inventory", str(inventory_path), "--assessment", str(assessment_path), "--out", str(out)], expected)
    return payload, out


def main():
    passed = []
    case = base_case()
    case["output_contract"] = schema()
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        extracted, inventory_path = extract_case(work, case)
        assert extracted["document_mode"] == "fulltext" and extracted["section_count"] == 4
        passed.append("extract locates 4 sections and the declared study type")

        appraise_with(work, inventory_path, base_assessment(), "blocked.json", 1)
        passed.append("unverified inventory blocks appraisal")

        verify(inventory_path)
        payload, appraisal_path = appraise_with(work, inventory_path, base_assessment())
        appraisal = json.loads(appraisal_path.read_text(encoding="utf-8"))
        assert appraisal["overall"]["grade"] == "moderate"
        assert appraisal["overall"]["counts"] == {"concern": 1, "not_assessable": 0, "not_reported": 0, "supported": 6}
        assert appraisal["overall"]["critical_concerns"] == []
        assert len(appraisal["dimensions"]) == 7 and len(appraisal["bias_domains"]) == 5
        passed.append("full appraisal: 7 dimensions, 5 bias domains, derived grade moderate")

        result_path = work / "result.json"
        write(result_path, final_result(appraisal))
        checked = run(["check", "--inventory", str(inventory_path), "--appraisal", str(appraisal_path), "--result", str(result_path)])
        assert checked["status"] == "checked", checked
        passed.append("valid recursive-schema delivery accepted")

        first_hash = hashlib.sha256(appraisal_path.read_bytes()).hexdigest()
        appraise_with(work, inventory_path, base_assessment())
        assert first_hash == hashlib.sha256(appraisal_path.read_bytes()).hexdigest()
        passed.append("repeat appraisal byte-identical")

        bad = base_assessment()
        bad["dimensions"][0]["evidence"][0]["quote"] = "Allocation was performed by telephone lottery"
        payload, _ = appraise_with(work, inventory_path, bad, "fake-quote.json", 1)
        assert any("not found verbatim" in message for message in payload["errors"])
        passed.append("fabricated evidence quote rejected")

        bad = base_assessment()
        bad["dimensions"][3]["evidence"][0]["section_id"] = "S001"
        appraise_with(work, inventory_path, bad, "wrong-section.json", 1)
        passed.append("quote attributed to the wrong section rejected")

        bad = base_assessment()
        bad["dimensions"].pop()
        payload, _ = appraise_with(work, inventory_path, bad, "missing-dim.json", 1)
        assert any("dimensions missing" in message for message in payload["errors"])
        passed.append("missing rubric dimension rejected")

        bad = base_assessment()
        bad["dimensions"][0] = dim("design_randomization", "not_assessable", rationale="cannot judge")
        appraise_with(work, inventory_path, bad, "no-missing-info.json", 1)
        passed.append("not_assessable without missing_info rejected")

        bad = base_assessment()
        bad["dimensions"][0]["confidence"] = 1.5
        appraise_with(work, inventory_path, bad, "bad-confidence.json", 1)
        passed.append("out-of-range confidence rejected")

        bad = base_assessment()
        bad["overall_grade"] = "low"
        payload, _ = appraise_with(work, inventory_path, bad, "asserted-grade.json", 1)
        assert any("contradicts the computed grade" in message for message in payload["errors"])
        passed.append("hand-asserted grade contradicting the rule rejected")

        bad = base_assessment()
        bad["bias_domains"][0]["state"] = "maybe"
        appraise_with(work, inventory_path, bad, "bad-state.json", 1)
        passed.append("invalid bias state rejected")

        bad = base_assessment()
        bad["bias_domains"][0]["evidence"] = []
        appraise_with(work, inventory_path, bad, "bias-no-evidence.json", 1)
        passed.append("definite/probable/no_sign bias state without evidence rejected")

        high = base_assessment()
        high["dimensions"][4] = dim("statistics_analysis", "concern", "Analysis followed intention-to-treat", "S002", rationale="ITT claimed but imputation model unspecified for the primary estimand")
        _, high_path = appraise_with(work, inventory_path, high, "high.json")
        high_appraisal = json.loads(high_path.read_text(encoding="utf-8"))
        assert high_appraisal["overall"]["grade"] == "high"
        assert high_appraisal["overall"]["critical_concerns"] == ["statistics_analysis"]
        passed.append("critical concern escalates grade to high with explicit critical list")

        tampered = copy.deepcopy(appraisal)
        tampered["overall"]["grade"] = "low"
        write(work / "tampered-appraisal.json", tampered)
        write(work / "tampered-result.json", final_result(tampered))
        rejected = run(["check", "--inventory", str(inventory_path), "--appraisal", str(work / "tampered-appraisal.json"), "--result", str(work / "tampered-result.json")], 1)
        assert any("recomputation" in message or "re-verification" in message for message in rejected["errors"])
        passed.append("tampered grade rejected by recomputation at final gate")

        abstract_case = {"case_id": "synthetic-appraisal-abstract", "study_type": "randomized_trial", "document": {"title": "Abstract only", "abstract": "This randomized trial reports that intervention X lowers HbA1c by 0.8% in adults with type 2 diabetes. The primary outcome was HbA1c change at 24 weeks."}, "output_contract": schema()}
        _, abstract_path = extract_case(work, abstract_case, "abstract-case.json", "abstract")
        abstract_inventory = verify(abstract_path)
        assert abstract_inventory["document"]["mode"] == "abstract_only"
        bad = base_assessment()
        payload, _ = appraise_with(work, abstract_path, bad, "abstract-overclaim.json", 1)
        assert any("cannot be judged from an abstract" in message for message in payload["errors"])
        passed.append("fulltext-required dimension judged from abstract rejected")

        abstract_assessment = {
            "study_type": "randomized_trial",
            "dimensions": [
                dim("design_randomization", "not_assessable", missing_info="fulltext methods not available"),
                dim("design_blinding", "not_assessable", missing_info="fulltext methods not available"),
                dim("sample_power", "not_assessable", missing_info="fulltext methods not available"),
                dim("outcomes_measurement", "supported", "primary outcome was HbA1c change at 24 weeks", "S001"),
                dim("statistics_analysis", "not_assessable", missing_info="fulltext analysis section not available"),
                dim("reporting_completeness", "not_assessable", missing_info="fulltext flow and harms not available"),
                dim("conclusion_support", "supported", "intervention X lowers HbA1c by 0.8%", "S001"),
            ],
            "bias_domains": [{"domain_id": domain, "state": "insufficient", "evidence": [], "rationale": "abstract does not report conduct details"} for domain in ("selection", "performance", "detection", "attrition", "reporting")],
            "review_flags": [],
        }
        _, abstract_appraisal_path = appraise_with(work, abstract_path, abstract_assessment, "abstract-appraisal.json")
        abstract_appraisal = json.loads(abstract_appraisal_path.read_text(encoding="utf-8"))
        assert abstract_appraisal["document_mode"] == "abstract_only"
        assert any("abstract_only" in note for note in abstract_appraisal["uncertainty"])
        write(work / "abstract-result.json", final_result(abstract_appraisal))
        run(["check", "--inventory", str(abstract_path), "--appraisal", str(abstract_appraisal_path), "--result", str(work / "abstract-result.json")])
        passed.append("abstract-only appraisal: forced abstention, scope limitation recorded")

        empty_case = {"case_id": "synthetic-appraisal-empty", "study_type": "randomized_trial", "document": {"title": "Unavailable fulltext"}, "output_contract": schema()}
        _, empty_path = extract_case(work, empty_case, "empty-case.json", "empty")
        verify(empty_path)
        empty_assessment = {
            "study_type": "randomized_trial",
            "dimensions": [dim(spec, "not_assessable", missing_info="no readable text provided") for spec in ("design_randomization", "design_blinding", "sample_power", "outcomes_measurement", "statistics_analysis", "reporting_completeness", "conclusion_support")],
            "bias_domains": [{"domain_id": domain, "state": "insufficient", "evidence": [], "rationale": "no readable text"} for domain in ("selection", "performance", "detection", "attrition", "reporting")],
            "review_flags": [],
        }
        _, empty_appraisal_path = appraise_with(work, empty_path, empty_assessment, "empty-appraisal.json")
        empty_appraisal = json.loads(empty_appraisal_path.read_text(encoding="utf-8"))
        assert empty_appraisal["overall"]["grade"] == "insufficient_evidence"
        write(work / "empty-result.json", final_result(empty_appraisal))
        run(["check", "--inventory", str(empty_path), "--appraisal", str(empty_appraisal_path), "--result", str(work / "empty-result.json")])
        passed.append("empty document: all abstain, grade insufficient_evidence, valid delivery")

        undeclared_case = base_case()
        undeclared_case["case_id"] = "synthetic-appraisal-undeclared"
        del undeclared_case["study_type"]
        _, undeclared_path = extract_case(work, undeclared_case, "undeclared-case.json", "undeclared")
        verify(undeclared_path)
        bad = base_assessment()
        appraise_with(work, undeclared_path, bad, "undeclared-no-evidence.json", 1)
        good = base_assessment()
        good["study_type_evidence"] = {"section_id": "S001", "quote": "computer-generated sequence"}
        _, undeclared_appraisal_path = appraise_with(work, undeclared_path, good, "undeclared-appraisal.json")
        undeclared_appraisal = json.loads(undeclared_appraisal_path.read_text(encoding="utf-8"))
        assert undeclared_appraisal["study_type"] == "randomized_trial"
        passed.append("undeclared study type needs verbatim design evidence; accepted with it")

        dropped = final_result(appraisal)
        dropped["dimensions"] = dropped["dimensions"][:4]
        write(work / "dropped-result.json", dropped)
        rejected = run(["check", "--inventory", str(inventory_path), "--appraisal", str(appraisal_path), "--result", str(work / "dropped-result.json")], 1)
        assert any("covers 4 of 7" in message for message in rejected["errors"])
        passed.append("result dropping dimensions rejected")

        partial = final_result(appraisal)
        partial["status"] = "partial"
        write(work / "partial-result.json", partial)
        rejected = run(["check", "--inventory", str(inventory_path), "--appraisal", str(appraisal_path), "--result", str(work / "partial-result.json")], 1)
        assert any("partial or unfinished" in message for message in rejected["errors"])
        passed.append("partial delivery cannot pass final gate")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
