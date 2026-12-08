#!/usr/bin/env python3
"""Nanopublication builder: atomic assertions, minimal verbatim evidence, provenance, TriG export.

Subcommands:
  init:    assertion template from case paragraphs.
  export:  validate assertions (granularity, evidence support, controlled relations,
           dedup) then write nanopubs.json + nanopubs.trig with provenance/pubinfo.
  check:   re-validate, export consistency, paragraph coverage, metadata-gap honesty,
           result contract.
Standard library only; deterministic; no network.
"""
import argparse
import json
import re
import sys
from pathlib import Path

RELATIONS = {"increases", "decreases", "correlates_with", "causes", "part_of", "uses", "measures", "outperforms", "associated_with", "reports_value"}
EVIDENCE_KINDS = {"direct", "indirect"}
PROVENANCE_FIELDS = ("paper_id", "doi", "title", "authors", "year", "version")


def read_json(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def clean_text(value):
    return re.sub(r"\s+", " ", value).strip() if isinstance(value, str) else ""


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    raise SystemExit(code)


def index_case(case):
    errors = []
    paragraphs = {}
    if not isinstance(case, dict):
        return ["case must be an object"], paragraphs
    plist = case.get("paragraphs", [])
    if not isinstance(plist, list):
        return ["case.paragraphs must be an array"], paragraphs
    for index, paragraph in enumerate(plist):
        if not isinstance(paragraph, dict) or not clean_text(paragraph.get("paragraph_id")) or not isinstance(paragraph.get("text"), str) or not paragraph["text"].strip():
            errors.append(f"paragraphs[{index}]: paragraph_id and non-empty text required")
            continue
        if paragraph["paragraph_id"] in paragraphs:
            errors.append(f"paragraphs[{index}]: duplicate paragraph_id")
            continue
        paragraphs[paragraph["paragraph_id"]] = paragraph["text"]
    return errors, paragraphs


def sentence_count(statement):
    return len(re.findall(r"[.!?](?:\s|$)", statement))


def validate_assertions(case, assertions_doc, paragraphs):
    errors = []
    assertions = assertions_doc.get("assertions") if isinstance(assertions_doc, dict) else None
    if not isinstance(assertions, list):
        return ["assertions.assertions must be an array"], []
    seen_ids = set()
    seen_triples = set()
    for index, assertion in enumerate(assertions):
        label = f"assertions[{index}]"
        if not isinstance(assertion, dict) or not clean_text(assertion.get("assertion_id")):
            errors.append(f"{label}: assertion_id required")
            continue
        aid = assertion["assertion_id"]
        if aid in seen_ids:
            errors.append(f"{label}: duplicate assertion_id {aid}")
            continue
        seen_ids.add(aid)
        relation = assertion.get("relation")
        if relation not in RELATIONS:
            errors.append(f"{aid}: relation must be one of the controlled vocabulary {sorted(RELATIONS)}")
        subject, obj = assertion.get("subject"), assertion.get("object")
        if not clean_text(subject) or not clean_text(obj):
            errors.append(f"{aid}: subject and object required")
            continue
        statement = assertion.get("statement")
        if not clean_text(statement):
            errors.append(f"{aid}: statement required")
        else:
            if len(statement) > 400 or sentence_count(statement) > 1 or "; " in statement:
                errors.append(f"{aid}: statement must be a single atomic claim (<=400 chars, one sentence, no conjoined clauses)")
            if any(statement == text for text in paragraphs.values()):
                errors.append(f"{aid}: statement dumps a whole paragraph; split into atomic assertions")
        evidence = assertion.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"{aid}: at least one evidence item required")
            continue
        support_text = []
        for eindex, item in enumerate(evidence):
            if not isinstance(item, dict) or item.get("paragraph_id") not in paragraphs:
                errors.append(f"{aid}: evidence[{eindex}] references unknown paragraph")
                continue
            quote = item.get("quote")
            if not isinstance(quote, str) or not quote.strip():
                errors.append(f"{aid}: evidence[{eindex}] empty quote")
                continue
            if quote not in paragraphs[item["paragraph_id"]]:
                errors.append(f"{aid}: evidence[{eindex}] quote not found verbatim in paragraph {item['paragraph_id']}")
                continue
            support_text.append(quote)
        joined = " ".join(support_text).casefold()
        if subject.casefold() not in joined:
            errors.append(f"{aid}: subject {subject!r} not present in its evidence quotes")
        if obj.casefold() not in joined:
            errors.append(f"{aid}: object {obj!r} not present in its evidence quotes")
        kind = assertion.get("evidence_kind")
        if kind not in EVIDENCE_KINDS:
            errors.append(f"{aid}: evidence_kind must be direct/indirect")
        elif kind == "indirect" and not clean_text(assertion.get("inference_basis")):
            errors.append(f"{aid}: indirect evidence requires inference_basis")
        confidence = assertion.get("confidence")
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) or not 0 <= confidence <= 1:
            errors.append(f"{aid}: confidence must be number 0..1")
        if not clean_text(assertion.get("confidence_basis")):
            errors.append(f"{aid}: confidence_basis required")
        triple = (subject.casefold(), relation, obj.casefold(), clean_text(assertion.get("conditions")))
        if triple in seen_triples:
            errors.append(f"{aid}: duplicate assertion triple (subject, relation, object, conditions); merge instead")
        seen_triples.add(triple)
    return errors, assertions


def command_init(args):
    case = read_json(args.case)
    errors, paragraphs = index_case(case)
    if errors:
        emit({"status": "invalid", "errors": errors[:40]}, 1)
    template = {"assertions": [{"assertion_id": "A001", "subject": "", "relation": "", "object": "", "conditions": None, "statement": "", "evidence": [{"paragraph_id": pid, "quote": ""}], "evidence_kind": "direct", "inference_basis": None, "confidence": 0.0, "confidence_basis": ""} for pid in paragraphs]}
    write_json(args.out, template)
    emit({"status": "initialized", "paragraph_count": len(paragraphs), "relation_vocabulary": sorted(RELATIONS), "template": args.out})


def build_export(case, assertions):
    paper = case.get("paper", {}) if isinstance(case, dict) else {}
    provenance = {field: paper.get(field) for field in PROVENANCE_FIELDS}
    nanopubs = []
    for assertion in assertions:
        nanopubs.append({
            "assertion_id": assertion["assertion_id"],
            "assertion": {"subject": assertion["subject"], "relation": assertion["relation"], "object": assertion["object"], "conditions": assertion.get("conditions"), "statement": assertion["statement"]},
            "evidence": assertion["evidence"],
            "evidence_kind": assertion["evidence_kind"],
            "inference_basis": assertion.get("inference_basis"),
            "confidence": assertion["confidence"],
            "confidence_basis": assertion["confidence_basis"],
            "provenance": provenance,
            "pubinfo": {"case_id": clean_text(case.get("case_id")), "source_paragraphs": sorted({item["paragraph_id"] for item in assertion["evidence"] if isinstance(item, dict) and item.get("paragraph_id")})},
        })
    return {"case_id": clean_text(case.get("case_id")), "nanopubs": nanopubs}


def trig_text(export):
    lines = ["@prefix np: <http://www.nanopub.org/nschema#> .", "@prefix ex: <urn:synthetic:> .", ""]
    for nanopub in export["nanopubs"]:
        aid = nanopub["assertion_id"]
        assertion = nanopub["assertion"]
        lines.append(f"ex:{aid} {{")
        lines.append(f"  ex:{aid} a np:Nanopublication ; np:hasAssertion ex:{aid}-assertion ; np:hasProvenance ex:{aid}-provenance ; np:hasPublicationInfo ex:{aid}-pubinfo .")
        lines.append(f"}}")
        lines.append(f"ex:{aid}-assertion {{")
        lines.append(f"  ex:subject-{aid} ex:{assertion['relation']} ex:object-{aid} .")
        lines.append(f"}}")
        lines.append(f"ex:{aid}-provenance {{")
        for item in nanopub["evidence"]:
            lines.append(f"  ex:{aid} ex:evidenceParagraph \"{item.get('paragraph_id')}\" .")
        lines.append(f"}}")
        lines.append(f"ex:{aid}-pubinfo {{")
        lines.append(f"  ex:{aid} ex:caseId \"{nanopub['pubinfo']['case_id']}\" .")
        lines.append(f"}}")
        lines.append("")
    return "\n".join(lines)


def command_export(args):
    case = read_json(args.case)
    assertions_doc = read_json(args.assertions)
    errors, paragraphs = index_case(case)
    validation_errors, assertions = validate_assertions(case, assertions_doc, paragraphs)
    errors.extend(validation_errors)
    if errors:
        emit({"status": "invalid", "errors": errors[:60]}, 1)
    export = build_export(case, assertions)
    write_json(args.out + "/nanopubs.json", export)
    Path(args.out + "/nanopubs.trig").write_text(trig_text(export), encoding="utf-8")
    emit({"status": "exported", "assertion_count": len(assertions), "json_output": args.out + "/nanopubs.json", "trig_output": args.out + "/nanopubs.trig"})


def command_check(args):
    case = read_json(args.case)
    assertions_doc = read_json(args.assertions)
    export = read_json(args.export)
    result = read_json(args.result)
    errors = []
    warnings = []
    if not isinstance(result, dict):
        emit({"status": "invalid", "errors": ["result must be an object"]}, 1)
    case_errors, paragraphs = index_case(case)
    errors.extend(f"case: {message}" for message in case_errors)
    validation_errors, assertions = validate_assertions(case, assertions_doc, paragraphs)
    errors.extend(validation_errors)
    expected_export = build_export(case, assertions)
    if export != expected_export:
        errors.append("export differs from validated assertions/provenance (regenerate with export, do not hand-edit)")
    trig_path = Path(args.trig) if args.trig else None
    if trig_path is not None:
        if not trig_path.is_file():
            errors.append("nanopubs.trig missing")
        else:
            trig = trig_path.read_text(encoding="utf-8")
            for assertion in assertions:
                if isinstance(assertion, dict) and assertion.get("assertion_id") and f"ex:{assertion['assertion_id']} " not in trig:
                    errors.append(f"trig missing assertion {assertion['assertion_id']}")
    paper = case.get("paper", {}) if isinstance(case, dict) else {}
    gaps = [field for field in PROVENANCE_FIELDS if paper.get(field) in (None, "", [])]
    declared_gaps = result.get("metadata_gaps", [])
    if not isinstance(declared_gaps, list):
        errors.append("result.metadata_gaps must be an array")
        declared_gaps = []
    for field in gaps:
        if field not in declared_gaps:
            errors.append(f"missing provenance field {field!r} must be declared in result.metadata_gaps (no fabrication)")
    if gaps and clean_text(result.get("status")) == "complete":
        errors.append("metadata gaps exist; result cannot be complete")
    cited = set()
    for assertion in assertions:
        if isinstance(assertion, dict):
            for item in assertion.get("evidence", []):
                if isinstance(item, dict):
                    cited.add(item.get("paragraph_id"))
    unused = result.get("unused_paragraphs", [])
    if not isinstance(unused, list):
        errors.append("result.unused_paragraphs must be an array")
        unused = []
    declared_unused = {item.get("paragraph_id") for item in unused if isinstance(item, dict) and clean_text(item.get("reason"))}
    for pid in paragraphs:
        if pid not in cited and pid not in declared_unused:
            errors.append(f"paragraph {pid} neither supports an assertion nor declared unused with reason")
    case_id = clean_text(case.get("case_id"))
    if case_id and result.get("case_id") != case_id:
        errors.append("result case_id does not match input")
    status = clean_text(result.get("status"))
    if status not in {"complete", "partial", "insufficient_evidence", "failed"}:
        errors.append("result.status must be complete/partial/insufficient_evidence/failed")
    contract = case.get("output_contract")
    if isinstance(contract, dict):
        for key in contract.get("required", []):
            if key not in result:
                errors.append(f"result missing output_contract field: {key}")
    if not any(key in result for key in ("uncertainty", "limitations", "uncertainties")):
        warnings.append("no uncertainty/limitations field; confirm output_contract")
    emit({"status": "invalid" if errors else ("checked_with_warnings" if warnings else "checked"), "assertion_count": len(assertions), "paragraph_count": len(paragraphs), "errors": errors[:60], "warnings": warnings}, 1 if errors else 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--case", required=True)
    init.add_argument("--out", required=True)
    init.set_defaults(func=command_init)
    export = sub.add_parser("export")
    export.add_argument("--case", required=True)
    export.add_argument("--assertions", required=True)
    export.add_argument("--out", required=True)
    export.set_defaults(func=command_export)
    check = sub.add_parser("check")
    check.add_argument("--case", required=True)
    check.add_argument("--assertions", required=True)
    check.add_argument("--export", required=True)
    check.add_argument("--result", required=True)
    check.add_argument("--trig", default=None)
    check.set_defaults(func=command_check)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError) as error:
        emit({"status": "error", "message": str(error)}, 2)


if __name__ == "__main__":
    main()
