#!/usr/bin/env python3
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/nanopub.py"


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"expected exit {expected}, got {completed.returncode}: {completed.stdout}\n{completed.stderr}")
    return json.loads(completed.stdout)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def base_case():
    return {
        "case_id": "synthetic-nanopub-001",
        "output_contract": {"required": ["case_id", "status", "assertion_ids", "unused_paragraphs", "uncertainty"]},
        "paper": {"paper_id": "P-DEMO", "doi": "10.0001/demo", "title": "Synthetic demo study", "authors": ["A. Author"], "year": 2024, "version": "v1"},
        "paragraphs": [
            {"paragraph_id": "PA1", "section": "Results", "text": "Biochar A increases the adsorption capacity of methylene blue by 25% compared with pristine biochar."},
            {"paragraph_id": "PA2", "section": "Results", "text": "The adsorption capacity of Biochar A reaches 12.5 mg/g at pH 7."},
            {"paragraph_id": "PA3", "section": "Acknowledgements", "text": "We thank the funding agency for support."},
        ],
    }


def base_assertions():
    return {"assertions": [
        {"assertion_id": "A001", "subject": "Biochar A", "relation": "increases", "object": "adsorption capacity", "conditions": "methylene blue system; versus pristine biochar", "statement": "Biochar A increases methylene blue adsorption capacity by 25% versus pristine biochar.", "evidence": [{"paragraph_id": "PA1", "quote": "Biochar A increases the adsorption capacity of methylene blue by 25%"}], "evidence_kind": "direct", "inference_basis": None, "confidence": 0.9, "confidence_basis": "explicit quantitative statement in source"},
        {"assertion_id": "A002", "subject": "Biochar A", "relation": "reports_value", "object": "12.5 mg/g", "conditions": "at pH 7", "statement": "Biochar A adsorption capacity is 12.5 mg/g at pH 7.", "evidence": [{"paragraph_id": "PA2", "quote": "adsorption capacity of Biochar A reaches 12.5 mg/g at pH 7"}], "evidence_kind": "direct", "inference_basis": None, "confidence": 0.95, "confidence_basis": "explicit value with condition"},
        {"assertion_id": "A003", "subject": "Biochar A", "relation": "associated_with", "object": "pH 7", "conditions": None, "statement": "Biochar A reported performance is associated with pH 7 conditions.", "evidence": [{"paragraph_id": "PA2", "quote": "The adsorption capacity of Biochar A reaches 12.5 mg/g at pH 7."}], "evidence_kind": "indirect", "inference_basis": "value reported only at pH 7; association inferred, not a causal claim", "confidence": 0.5, "confidence_basis": "single-condition report limits generalization"},
    ]}


def base_result():
    return {"case_id": "synthetic-nanopub-001", "status": "complete", "assertion_ids": ["A001", "A002", "A003"], "metadata_gaps": [], "unused_paragraphs": [{"paragraph_id": "PA3", "reason": "acknowledgements contain no scientific claim"}], "uncertainty": ["A003 is an indirect association"]}


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        write(work / "case.json", base_case())
        initialized = run(["init", "--case", str(work / "case.json"), "--out", str(work / "template.json")])
        assert initialized["paragraph_count"] == 3
        write(work / "assertions.json", base_assertions())
        exported = run(["export", "--case", str(work / "case.json"), "--assertions", str(work / "assertions.json"), "--out", str(work)])
        assert exported["assertion_count"] == 3
        trig = (work / "nanopubs.trig").read_text(encoding="utf-8")
        assert all(f"ex:{aid} " in trig for aid in ("A001", "A002", "A003"))
        first_hash = hashlib.sha256((work / "nanopubs.json").read_bytes()).hexdigest()
        run(["export", "--case", str(work / "case.json"), "--assertions", str(work / "assertions.json"), "--out", str(work)])
        assert first_hash == hashlib.sha256((work / "nanopubs.json").read_bytes()).hexdigest()
        passed.append("atomic assertions exported to JSON+TriG with provenance, deterministic")

        export_doc = json.loads((work / "nanopubs.json").read_text(encoding="utf-8"))
        write(work / "result.json", base_result())

        def check(assertions=None, export=None, result=None, case=None, expected=0):
            write(work / "a.json", assertions if assertions is not None else base_assertions())
            write(work / "e.json", export if export is not None else export_doc)
            write(work / "r.json", result if result is not None else base_result())
            write(work / "c.json", case if case is not None else base_case())
            return run(["check", "--case", str(work / "c.json"), "--assertions", str(work / "a.json"), "--export", str(work / "e.json"), "--result", str(work / "r.json"), "--trig", str(work / "nanopubs.trig")], expected)

        assert check()["status"] == "checked"
        passed.append("full evidence/provenance/coverage gate accepted")

        bad = base_assertions()
        bad["assertions"][0]["evidence"][0]["quote"] = "Biochar A increases the capacity by 90%"
        write(work / "bad.json", bad)
        rejected = run(["export", "--case", str(work / "case.json"), "--assertions", str(work / "bad.json"), "--out", str(work / "bad")], 1)
        assert any("not found verbatim" in message for message in rejected["errors"])
        passed.append("fabricated evidence quote rejected")

        bad = base_assertions()
        bad["assertions"][0]["subject"] = "Graphene X"
        write(work / "bad.json", bad)
        rejected = run(["export", "--case", str(work / "case.json"), "--assertions", str(work / "bad.json"), "--out", str(work / "bad")], 1)
        assert any("not present in its evidence" in message for message in rejected["errors"])
        passed.append("subject absent from evidence rejected")

        bad = base_assertions()
        bad["assertions"][0]["relation"] = "proves_everything"
        write(work / "bad.json", bad)
        rejected = run(["export", "--case", str(work / "case.json"), "--assertions", str(work / "bad.json"), "--out", str(work / "bad")], 1)
        assert any("controlled vocabulary" in message for message in rejected["errors"])
        passed.append("relation outside controlled vocabulary rejected")

        bad = base_assertions()
        bad["assertions"][2]["inference_basis"] = None
        write(work / "bad.json", bad)
        rejected = run(["export", "--case", str(work / "case.json"), "--assertions", str(work / "bad.json"), "--out", str(work / "bad")], 1)
        assert any("inference_basis" in message for message in rejected["errors"])
        passed.append("indirect evidence without basis rejected")

        bad = base_assertions()
        paragraph_text = base_case()["paragraphs"][0]["text"]
        bad["assertions"][0]["statement"] = paragraph_text
        bad["assertions"][0]["evidence"] = [{"paragraph_id": "PA1", "quote": paragraph_text}]
        write(work / "bad.json", bad)
        rejected = run(["export", "--case", str(work / "case.json"), "--assertions", str(work / "bad.json"), "--out", str(work / "bad")], 1)
        assert any("dumps a whole paragraph" in message for message in rejected["errors"])
        bad["assertions"][0]["statement"] = "Biochar A increases capacity. It also decreases cost."
        write(work / "bad.json", bad)
        rejected = run(["export", "--case", str(work / "case.json"), "--assertions", str(work / "bad.json"), "--out", str(work / "bad")], 1)
        assert any("single atomic claim" in message for message in rejected["errors"])
        passed.append("paragraph dumping and compound statements rejected")

        bad = base_assertions()
        duplicate = copy.deepcopy(bad["assertions"][0])
        duplicate["assertion_id"] = "A004"
        bad["assertions"].append(duplicate)
        write(work / "bad.json", bad)
        rejected = run(["export", "--case", str(work / "case.json"), "--assertions", str(work / "bad.json"), "--out", str(work / "bad")], 1)
        assert any("duplicate assertion triple" in message for message in rejected["errors"])
        passed.append("duplicate triple rejected")

        gap_case = base_case()
        gap_case["paper"]["year"] = None
        rejected = check(case=gap_case, expected=1)
        assert any("metadata_gaps" in message for message in rejected["errors"])
        gap_result = base_result()
        gap_result["metadata_gaps"] = ["year"]
        gap_result["status"] = "partial"
        gap_export = copy.deepcopy(export_doc)
        for nanopub in gap_export["nanopubs"]:
            nanopub["provenance"]["year"] = None
        assert check(case=gap_case, export=gap_export, result=gap_result)["status"] in {"checked", "checked_with_warnings"}
        passed.append("missing provenance must be declared, not fabricated; partial accepted")

        bad_result = base_result()
        bad_result["unused_paragraphs"] = []
        rejected = check(result=bad_result, expected=1)
        assert any("neither supports an assertion nor declared unused" in message for message in rejected["errors"])
        passed.append("unused paragraph without declaration rejected")

        tampered = copy.deepcopy(export_doc)
        tampered["nanopubs"][0]["provenance"]["doi"] = "10.9999/fake"
        rejected = check(export=tampered, expected=1)
        assert any("export differs" in message for message in rejected["errors"])
        passed.append("hand-edited export provenance rejected")

        empty_case = base_case()
        empty_case["paragraphs"] = []
        empty_result = {"case_id": "synthetic-nanopub-001", "status": "complete", "assertion_ids": [], "metadata_gaps": [], "unused_paragraphs": [], "uncertainty": ["empty source"]}
        assert check(assertions={"assertions": []}, export={"case_id": "synthetic-nanopub-001", "nanopubs": []}, result=empty_result, case=empty_case)["status"] in {"checked", "checked_with_warnings"}
        passed.append("empty source yields valid empty delivery")

        bad_result = base_result()
        del bad_result["assertion_ids"]
        rejected = check(result=bad_result, expected=1)
        assert any("output_contract field: assertion_ids" in message for message in rejected["errors"])
        passed.append("missing contract field rejected")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
