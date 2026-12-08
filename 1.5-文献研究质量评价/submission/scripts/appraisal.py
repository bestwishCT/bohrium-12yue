#!/usr/bin/env python3
"""Evidence-anchored literature quality appraisal.

Rubric-driven dimensions, verbatim section-located evidence, four-state bias
domains, abstention when evidence is insufficient, and a computed risk grade.
Python 3.9+ standard library only. Subcommands: extract -> appraise -> check.
"""
import argparse
import json
import re
import sys
from pathlib import Path

JUDGMENTS = {"supported", "concern", "not_reported", "not_assessable"}
BIAS_STATES = {"definite", "probable", "no_sign", "insufficient"}
GRADES = ("insufficient_evidence", "high", "moderate", "low")
RUBRIC_PATH = Path(__file__).resolve().parent.parent / "references" / "rubrics.json"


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
    if value is None:
        return ""
    if isinstance(value, str):
        return re.sub(r"\s+", " ", value).strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return ""


def quote_in_text(quote, text):
    return bool(clean_text(quote)) and clean_text(quote) in clean_text(text)


def load_rubric():
    rubric = read_json(RUBRIC_PATH)
    if not isinstance(rubric.get("study_types"), dict) or not rubric["study_types"]:
        raise ValueError("rubrics.json must define study_types")
    return rubric


def iter_nodes(value, path="$"):
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from iter_nodes(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from iter_nodes(child, f"{path}[{index}]")


def resolve_path(case, path):
    if not isinstance(path, str) or not path.startswith("$"):
        raise ValueError("path must be a JSON path starting with $")
    current = case
    for match in re.finditer(r"\.([^.[\]]+)|\[(\d+)\]", path):
        key, index = match.groups()
        if key is not None:
            if not isinstance(current, dict) or key not in current:
                raise ValueError(f"path does not exist: {path}")
            current = current[key]
        else:
            if not isinstance(current, list) or int(index) >= len(current):
                raise ValueError(f"path does not exist: {path}")
            current = current[int(index)]
    return current


def locate_document(case, explicit):
    if explicit:
        document = resolve_path(case, explicit)
        if not isinstance(document, dict):
            raise ValueError("--document-path must identify the document object")
        return explicit, document
    for path, value in iter_nodes(case):
        if isinstance(value, dict) and path.rsplit(".", 1)[-1] in {"document", "paper", "fulltext_record"}:
            return path, value
    for path, value in iter_nodes(case):
        if isinstance(value, dict) and any(key in value for key in ("sections", "fulltext", "abstract")):
            return path, value
    raise ValueError("Cannot locate the document; rerun with --document-path JSON path")


def build_sections(document, doc_path):
    sections = []
    raw_sections = document.get("sections")
    if isinstance(raw_sections, list) and raw_sections:
        for index, section in enumerate(raw_sections):
            if not isinstance(section, dict) or not clean_text(section.get("text")):
                raise ValueError(f"{doc_path}.sections[{index}] must be an object with non-empty text")
            section_id = clean_text(section.get("section_id")) or f"S{index + 1:03d}"
            sections.append({"section_id": section_id, "heading": clean_text(section.get("heading")), "text": section["text"], "source_path": f"{doc_path}.sections[{index}]"})
        return sections, "fulltext"
    for key in ("fulltext", "text"):
        if clean_text(document.get(key)):
            return [{"section_id": "S001", "heading": "fulltext", "text": document[key], "source_path": f"{doc_path}.{key}"}], "fulltext"
    abstract = document.get("abstract")
    if clean_text(abstract):
        return [{"section_id": "S001", "heading": "abstract", "text": abstract, "source_path": doc_path + ".abstract"}], "abstract_only"
    return [], "empty"


def command_extract(args):
    case = read_json(args.case)
    if not isinstance(case, dict):
        raise ValueError("case must be a JSON object")
    rubric = load_rubric()
    doc_path, document = locate_document(case, args.document_path)
    sections, mode = build_sections(document, doc_path)
    seen = set()
    for section in sections:
        if section["section_id"] in seen:
            raise ValueError(f"duplicate section_id in document: {section['section_id']}")
        seen.add(section["section_id"])
    study_type = clean_text(case.get("study_type") or document.get("study_type"))
    if study_type and study_type not in rubric["study_types"]:
        raise ValueError(f"study_type {study_type!r} not in rubric; choose from {sorted(rubric['study_types'])}")
    case_id = clean_text(case.get("case_id")) or clean_text(case.get("id"))
    inventory = {
        "case_id": case_id,
        "document_source_path": doc_path,
        "document_path_is_explicit": bool(args.document_path),
        "inventory_verified": False,
        "output_contract": case.get("output_contract"),
        "document": {"title": clean_text(document.get("title")), "mode": mode, "sections": sections},
        "declared_study_type": study_type,
        "rubric_version": rubric.get("version", ""),
        "available_study_types": sorted(rubric["study_types"]),
    }
    template = {
        "study_type": study_type or "unspecified",
        "study_type_evidence": None,
        "dimensions": [],
        "bias_domains": [],
        "review_flags": [],
    }
    write_json(args.out + "/inventory.json", inventory)
    write_json(args.out + "/assessment.template.json", template)
    print(json.dumps({"status": "extracted", "requires_inventory_verification": True, "case_id": case_id, "document_mode": mode, "section_count": len(sections), "declared_study_type": study_type or "unspecified", "inventory": args.out + "/inventory.json", "assessment_template": args.out + "/assessment.template.json"}, ensure_ascii=False))


def grade_of(dimensions, rubric_type):
    critical_ids = {item["id"] for item in rubric_type["dimensions"] if item["critical"]}
    judgments = {item["dimension_id"]: item["judgment"] for item in dimensions}
    if judgments and all(value == "not_assessable" for value in judgments.values()):
        return "insufficient_evidence"
    if any(judgments.get(dim) == "concern" for dim in critical_ids):
        return "high"
    if "concern" in judgments.values() or any(judgments.get(dim) == "not_reported" for dim in critical_ids):
        return "moderate"
    return "low"


def validate_assessment(inventory, assessment, rubric):
    errors = []
    if not isinstance(assessment, dict):
        return ["assessment must be a JSON object"], {}
    mode = inventory["document"]["mode"]
    sections = {item["section_id"]: item for item in inventory["document"]["sections"]}
    study_type = clean_text(assessment.get("study_type"))
    if study_type not in rubric["study_types"]:
        return [f"study_type must be one of {sorted(rubric['study_types'])}"], {}
    declared = inventory.get("declared_study_type")
    if declared and study_type != declared:
        errors.append(f"study_type {study_type!r} contradicts the case-declared type {declared!r}")
    if not declared:
        proof = assessment.get("study_type_evidence")
        if not isinstance(proof, dict) or proof.get("section_id") not in sections or not quote_in_text(proof.get("quote", ""), sections.get(proof.get("section_id"), {}).get("text", "")):
            errors.append("undeclared study_type requires study_type_evidence with a verbatim quote from a real section")
    rubric_type = rubric["study_types"][study_type]
    dimension_specs = {item["id"]: item for item in rubric_type["dimensions"]}
    domain_specs = {item["id"]: item for item in rubric_type["bias_domains"]}

    def check_evidence(owner, evidence, require_nonempty):
        if not isinstance(evidence, list) or (require_nonempty and not evidence):
            errors.append(f"{owner}: {'at least one' if require_nonempty else 'optional'} evidence item(s) required")
            return
        for proof in evidence:
            if not isinstance(proof, dict) or proof.get("section_id") not in sections:
                errors.append(f"{owner}: evidence must point to a real section_id")
                continue
            if not quote_in_text(proof.get("quote", ""), sections[proof["section_id"]]["text"]):
                errors.append(f"{owner}: quote not found verbatim (whitespace-normalized) in section {proof['section_id']}")

    dimensions = assessment.get("dimensions")
    if not isinstance(dimensions, list):
        return errors + ["dimensions must be a JSON array"], {}
    seen_dims = set()
    checked_dims = []
    for position, entry in enumerate(dimensions, 1):
        if not isinstance(entry, dict):
            errors.append(f"dimension #{position}: not an object")
            continue
        dim_id = clean_text(entry.get("dimension_id"))
        if dim_id not in dimension_specs:
            errors.append(f"dimension #{position}: unknown dimension_id {dim_id!r} for {study_type}")
            continue
        if dim_id in seen_dims:
            errors.append(f"{dim_id}: duplicate dimension entry")
            continue
        seen_dims.add(dim_id)
        spec = dimension_specs[dim_id]
        judgment = entry.get("judgment")
        if judgment not in JUDGMENTS:
            errors.append(f"{dim_id}: judgment must be one of {sorted(JUDGMENTS)}")
            continue
        if not clean_text(entry.get("rationale")):
            errors.append(f"{dim_id}: rationale required")
        confidence = entry.get("confidence")
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) or not 0 <= confidence <= 1:
            errors.append(f"{dim_id}: confidence must be a number 0..1")
        if mode == "empty" and judgment != "not_assessable":
            errors.append(f"{dim_id}: document has no text; only not_assessable is honest")
        if mode == "abstract_only" and spec["fulltext_required"] and judgment != "not_assessable":
            errors.append(f"{dim_id}: fulltext-required dimension cannot be judged from an abstract; use not_assessable")
        if judgment == "not_assessable":
            if not clean_text(entry.get("missing_info")):
                errors.append(f"{dim_id}: not_assessable requires missing_info describing the absent evidence")
            check_evidence(dim_id, entry.get("evidence", []), False)
        else:
            if entry.get("missing_info"):
                errors.append(f"{dim_id}: missing_info is only for not_assessable entries")
            check_evidence(dim_id, entry.get("evidence"), True)
        checked_dims.append(entry)
    missing_dims = sorted(set(dimension_specs) - seen_dims)
    if missing_dims:
        errors.append("dimensions missing for study type: " + ", ".join(missing_dims))
    domains = assessment.get("bias_domains")
    if not isinstance(domains, list):
        return errors + ["bias_domains must be a JSON array"], {}
    seen_domains = set()
    checked_domains = []
    for position, entry in enumerate(domains, 1):
        if not isinstance(entry, dict):
            errors.append(f"bias domain #{position}: not an object")
            continue
        domain_id = clean_text(entry.get("domain_id"))
        if domain_id not in domain_specs:
            errors.append(f"bias domain #{position}: unknown domain_id {domain_id!r} for {study_type}")
            continue
        if domain_id in seen_domains:
            errors.append(f"{domain_id}: duplicate bias domain entry")
            continue
        seen_domains.add(domain_id)
        state = entry.get("state")
        if state not in BIAS_STATES:
            errors.append(f"{domain_id}: state must be one of {sorted(BIAS_STATES)}")
            continue
        if not clean_text(entry.get("rationale")):
            errors.append(f"{domain_id}: rationale required")
        if mode == "empty" and state != "insufficient":
            errors.append(f"{domain_id}: document has no text; only insufficient is honest")
        if state == "insufficient":
            check_evidence(domain_id, entry.get("evidence", []), False)
        else:
            check_evidence(domain_id, entry.get("evidence"), True)
        checked_domains.append(entry)
    missing_domains = sorted(set(domain_specs) - seen_domains)
    if missing_domains:
        errors.append("bias domains missing for study type: " + ", ".join(missing_domains))
    flags = assessment.get("review_flags", [])
    if not isinstance(flags, list):
        errors.append("review_flags must be an array")
        flags = []
    known_targets = set(dimension_specs) | set(domain_specs)
    checked_flags = []
    for position, flag in enumerate(flags, 1):
        if not isinstance(flag, dict) or clean_text(flag.get("target_id")) not in known_targets:
            errors.append(f"review_flag #{position}: target_id must be a known dimension or domain")
            continue
        if not clean_text(flag.get("issue")) or not clean_text(flag.get("suggested_action")):
            errors.append(f"review_flag #{position}: issue and suggested_action required")
            continue
        checked_flags.append(flag)
    grade = grade_of(checked_dims, rubric_type) if not missing_dims and not errors else None
    if grade is not None and "overall_grade" in assessment and assessment["overall_grade"] != grade:
        errors.append(f"overall_grade {assessment['overall_grade']!r} contradicts the computed grade {grade!r}; the grade is derived, not asserted")
    return errors, {"study_type": study_type, "dimensions": checked_dims, "bias_domains": checked_domains, "review_flags": checked_flags, "grade": grade}


def compute_appraisal(inventory, assessment, rubric):
    context = None
    errors, context = validate_assessment(inventory, assessment, rubric)
    if errors:
        raise ValueError("; ".join(errors[:10]))
    rubric_type = rubric["study_types"][context["study_type"]]
    dimension_specs = {item["id"]: item for item in rubric_type["dimensions"]}
    mode = inventory["document"]["mode"]
    dimensions = []
    for entry in sorted(context["dimensions"], key=lambda item: item["dimension_id"]):
        spec = dimension_specs[entry["dimension_id"]]
        dimensions.append({
            "dimension_id": entry["dimension_id"],
            "label": spec["label"],
            "critical": spec["critical"],
            "fulltext_required": spec["fulltext_required"],
            "judgment": entry["judgment"],
            "evidence": entry.get("evidence", []),
            "rationale": clean_text(entry.get("rationale")),
            "missing_info": clean_text(entry.get("missing_info")),
            "confidence": entry["confidence"],
        })
    counts = {judgment: sum(item["judgment"] == judgment for item in dimensions) for judgment in sorted(JUDGMENTS)}
    uncertainty = []
    if mode == "abstract_only":
        uncertainty.append("document mode is abstract_only: fulltext-required dimensions are not_assessable; conclusions about design conduct are out of scope")
    if mode == "empty":
        uncertainty.append("document has no readable text; every dimension is not_assessable and the grade is insufficient_evidence")
    for item in dimensions:
        if item["judgment"] == "not_assessable":
            uncertainty.append(f"{item['dimension_id']}: not assessable - {item['missing_info']}")
        if item["judgment"] == "not_reported":
            uncertainty.append(f"{item['dimension_id']}: required item not reported in the available text")
    for entry in sorted(context["bias_domains"], key=lambda item: item["domain_id"]):
        if entry["state"] == "insufficient":
            uncertainty.append(f"bias {entry['domain_id']}: insufficient evidence to judge")
    return {
        "case_id": inventory["case_id"],
        "status": "complete",
        "study_type": context["study_type"],
        "study_type_evidence": assessment.get("study_type_evidence"),
        "document_mode": mode,
        "rubric_version": inventory.get("rubric_version", ""),
        "dimensions": dimensions,
        "bias_domains": sorted(context["bias_domains"], key=lambda item: item["domain_id"]),
        "overall": {"grade": context["grade"], "rule": rubric["grade_rule"], "counts": counts, "critical_concerns": sorted(item["dimension_id"] for item in dimensions if item["critical"] and item["judgment"] == "concern")},
        "review_flags": context["review_flags"],
        "uncertainty": uncertainty,
    }


def command_appraise(args):
    inventory = read_json(args.inventory)
    if inventory.get("inventory_verified") is not True:
        print(json.dumps({"status": "invalid", "errors": ["inventory_verified must be true after comparing the document sections and declared study type with the input"]}, ensure_ascii=False))
        raise SystemExit(1)
    rubric = load_rubric()
    assessment = read_json(args.assessment)
    errors, _ = validate_assessment(inventory, assessment, rubric)
    if errors:
        print(json.dumps({"status": "invalid", "error_count": len(errors), "errors": errors[:40]}, ensure_ascii=False, indent=2))
        raise SystemExit(1)
    appraisal = compute_appraisal(inventory, assessment, rubric)
    write_json(args.out, appraisal)
    print(json.dumps({"status": "ok", "study_type": appraisal["study_type"], "document_mode": appraisal["document_mode"], "overall": appraisal["overall"], "appraisal_output": args.out}, ensure_ascii=False))


def matches_json_type(value, expected):
    types = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    return expected in types and isinstance(value, types[expected])


def validate_schema(value, schema, path, errors, root=None):
    if root is None:
        root = schema
    if schema is True:
        return
    if schema is False:
        errors.append(f"{path}: schema forbids value")
        return
    if not isinstance(schema, dict):
        errors.append(f"{path}: schema must be an object or boolean")
        return
    if "$ref" in schema:
        reference = schema["$ref"]
        if not isinstance(reference, str) or not reference.startswith("#/"):
            errors.append(f"{path}: only local JSON Schema references are supported")
            return
        target = root
        for token in reference[2:].split("/"):
            token = token.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or token not in target:
                errors.append(f"{path}: unresolved schema reference {reference}")
                return
            target = target[token]
        validate_schema(value, target, path, errors, root)
        return
    for part in schema.get("allOf", []):
        validate_schema(value, part, path, errors, root)
    for keyword in ("anyOf", "oneOf"):
        if keyword in schema:
            matches = 0
            for branch in schema[keyword] if isinstance(schema[keyword], list) else []:
                branch_errors = []
                validate_schema(value, branch, path, branch_errors, root)
                if not branch_errors:
                    matches += 1
            valid = matches >= 1 if keyword == "anyOf" else matches == 1
            if not valid:
                errors.append(f"{path}: {keyword} did not match the required branches")
    expected = schema.get("type")
    if expected is not None:
        expected_types = expected if isinstance(expected, list) else [expected]
        if not any(matches_json_type(value, item) for item in expected_types):
            errors.append(f"{path}: expected type {expected}, got {type(value).__name__}")
            return
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: value is not in enum")
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: value does not match const")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: shorter than minLength")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: longer than maxLength")
        if "pattern" in schema:
            try:
                if not re.search(schema["pattern"], value):
                    errors.append(f"{path}: does not match pattern")
            except re.error:
                errors.append(f"{path}: invalid schema pattern")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: below minimum")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: above maximum")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: fewer than minItems")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: more than maxItems")
        items = schema.get("items")
        if isinstance(items, (dict, bool)):
            for index, child in enumerate(value):
                validate_schema(child, items, f"{path}[{index}]", errors, root)
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing required property {key}")
        properties = schema.get("properties", {})
        if isinstance(properties, dict):
            for key, child_schema in properties.items():
                if key in value:
                    validate_schema(value[key], child_schema, f"{path}.{key}", errors, root)
            if schema.get("additionalProperties") is False:
                for key in sorted(set(value) - set(properties)):
                    errors.append(f"{path}: additional property forbidden: {key}")


def scalar_strings(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return [clean_text(value)]
    if isinstance(value, dict):
        return [text for child in value.values() for text in scalar_strings(child)]
    if isinstance(value, list):
        return [text for child in value for text in scalar_strings(child)]
    return []


def command_check(args):
    inventory = read_json(args.inventory)
    appraisal = read_json(args.appraisal)
    result = read_json(args.result)
    rubric = load_rubric()
    errors = []
    warnings = []
    if inventory.get("inventory_verified") is not True:
        errors.append("inventory has not been explicitly verified against the input")
    if not isinstance(appraisal, dict) or not isinstance(appraisal.get("dimensions"), list):
        errors.append("appraisal must contain a dimensions array")
    else:
        assessment = {
            "study_type": appraisal.get("study_type"),
            "study_type_evidence": appraisal.get("study_type_evidence"),
            "dimensions": appraisal.get("dimensions", []),
            "bias_domains": appraisal.get("bias_domains", []),
            "review_flags": appraisal.get("review_flags", []),
            "overall_grade": (appraisal.get("overall") or {}).get("grade"),
        }
        try:
            recomputed = compute_appraisal(inventory, assessment, rubric)
            if recomputed != appraisal:
                errors.append("appraisal does not match recomputation from the document (judgments, evidence, grade or uncertainty were altered)")
        except ValueError as error:
            errors.append(f"appraisal re-verification: {error}")
    if not isinstance(result, dict):
        errors.append("result.json must contain a JSON object")
    else:
        if "case_id" not in result:
            errors.append("missing case_id")
        elif inventory["case_id"] and result["case_id"] != inventory["case_id"]:
            errors.append("case_id does not match input")
        status = clean_text(result.get("status", result.get("run_status")))
        if not status:
            errors.append("missing honest status field")
        elif status.casefold() in {"partial", "incomplete", "failed", "running", "pending"}:
            errors.append("partial or unfinished result cannot pass final delivery check")
        if not any(key in result for key in ("uncertainty", "uncertainties", "limitations")):
            warnings.append("no recognizable uncertainty/limitations field; confirm output_contract")
        contract = inventory.get("output_contract")
        if isinstance(contract, dict) and any(key in contract for key in ("type", "properties", "required", "items", "$ref", "oneOf", "anyOf", "allOf")):
            validate_schema(result, contract, "$", errors)
        elif isinstance(contract, dict):
            warnings.append("output_contract is not machine-readable JSON Schema; manually verify every original field")
        else:
            warnings.append("no machine-readable output_contract; manually verify every original required field")
        result_strings = set(scalar_strings(result))
        if isinstance(appraisal, dict):
            for item in appraisal.get("dimensions", []):
                if isinstance(item, dict) and clean_text(item.get("dimension_id")) not in result_strings:
                    errors.append(f"result.json has no traceable dimension_id {item.get('dimension_id')}")
            for item in appraisal.get("bias_domains", []):
                if isinstance(item, dict) and clean_text(item.get("domain_id")) not in result_strings:
                    errors.append(f"result.json has no traceable bias domain_id {item.get('domain_id')}")
            if "document_mode" in result and result["document_mode"] != appraisal.get("document_mode"):
                errors.append("result.document_mode differs from the actual document mode")
            if "overall" in result and result["overall"] != appraisal.get("overall"):
                errors.append("result.overall differs from the computed grade and counts")
            if "dimensions" in result:
                entries = result["dimensions"]
                if not isinstance(entries, list):
                    errors.append("result.dimensions must be an array")
                else:
                    if len(entries) != len(appraisal.get("dimensions", [])):
                        errors.append(f"result.dimensions covers {len(entries)} of {len(appraisal.get('dimensions', []))} rubric dimensions")
                    by_id = {item["dimension_id"]: item for item in appraisal.get("dimensions", []) if isinstance(item, dict)}
                    for entry in entries:
                        if not isinstance(entry, dict):
                            errors.append("result.dimensions entry is not an object")
                            continue
                        dim_id = clean_text(entry.get("dimension_id"))
                        if dim_id not in by_id:
                            errors.append(f"result.dimensions contains unknown dimension {dim_id!r}")
                            continue
                        if "judgment" in entry and entry["judgment"] != by_id[dim_id]["judgment"]:
                            errors.append(f"result judgment mismatch for {dim_id}")
            elif inventory["document"]["mode"] != "empty":
                warnings.append("result has no standard dimensions array; per-dimension judgments need manual verification")
    status = "invalid" if errors else "checked_with_warnings" if warnings else "checked"
    print(json.dumps({"status": status, "errors": errors[:60], "error_count": len(errors), "warnings": warnings}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Rubric-driven, evidence-anchored literature quality appraisal")
    subparsers = parser.add_subparsers(dest="command", required=True)
    extract = subparsers.add_parser("extract")
    extract.add_argument("--case", required=True)
    extract.add_argument("--out", required=True)
    extract.add_argument("--document-path")
    extract.set_defaults(func=command_extract)
    appraise = subparsers.add_parser("appraise")
    appraise.add_argument("--inventory", required=True)
    appraise.add_argument("--assessment", required=True)
    appraise.add_argument("--out", required=True)
    appraise.set_defaults(func=command_appraise)
    check = subparsers.add_parser("check")
    check.add_argument("--inventory", required=True)
    check.add_argument("--appraisal", required=True)
    check.add_argument("--result", required=True)
    check.set_defaults(func=command_check)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as error:
        print(json.dumps({"status": "error", "message": str(error)}, ensure_ascii=False))
        raise SystemExit(2)


if __name__ == "__main__":
    main()
