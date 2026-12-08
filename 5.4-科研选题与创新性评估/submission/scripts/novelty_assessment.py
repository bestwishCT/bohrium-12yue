#!/usr/bin/env python3
"""Evidence-bound validation core (Python 3.9+ standard library, deterministic, offline)."""
import argparse
import hashlib
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

SOURCE_ID_KEYS = ("source_id", "record_id", "paper_id", "doc_id", "id", "uid", "key")
TITLE_KEYS = ("title", "paper_title", "name", "标题", "题名")
TEXT_KEYS = ("abstract", "summary", "text", "content", "full_text", "fulltext", "body", "摘要", "正文", "片段")
YEAR_KEYS = ("year", "publication_year", "published_year", "年份")
EMPTY_LIST_LEAVES = {"sources", "records", "papers", "documents", "materials", "literature", "candidates"}
# Absolute completeness / novelty claims that a finite input snapshot can never support.
BANNED_CLAIMS = (
    "穷尽", "全部文献", "所有相关文献", "全球召回", "全局召回", "完全覆盖该领域",
    "尚无人研究", "无人研究", "无人涉足", "尚无任何人", "填补国际空白", "填补国内空白",
    "国际首创", "全球首创", "国内首创", "世界首次", "全球首次",
    "comprehensive coverage of all literature", "exhaustive search", "global recall",
    "no one has ever studied", "first in the world", "nobody has studied",
)


def read_json(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    raise SystemExit(code)


def clean_text(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return re.sub(r"\s+", " ", value).strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return ""


def first_value(record, keys):
    for key in keys:
        if key in record and clean_text(record[key]):
            return clean_text(record[key])
    return ""


def normalized_title(value):
    value = unicodedata.normalize("NFKC", clean_text(value)).casefold()
    return "".join(char for char in value if char.isalnum())


def iter_nodes(value, path="$"):
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from iter_nodes(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from iter_nodes(child, f"{path}[{index}]")


def source_score(path, records):
    if not records or not all(isinstance(item, dict) for item in records):
        return -1
    attributed = sum(bool(first_value(item, TITLE_KEYS + TEXT_KEYS)) for item in records)
    if not attributed:
        return -1
    hints = ("source", "record", "paper", "literature", "document", "corpus", "material", "candidate", "input")
    hint_score = 20 if any(hint in path.casefold() for hint in hints) else 0
    return attributed * 10 + len(records) + hint_score


def resolve_json_path(case, path):
    if not isinstance(path, str) or not path.startswith("$"):
        raise ValueError("--sources-path must be a JSON path starting with $")
    current = case
    for match in re.finditer(r"\.([^.[\]]+)|\[(\d+)\]", path):
        key, index = match.groups()
        if key is not None:
            if not isinstance(current, dict) or key not in current:
                raise ValueError(f"Sources path does not exist: {path}")
            current = current[key]
        else:
            if not isinstance(current, list) or int(index) >= len(current):
                raise ValueError(f"Sources path does not exist: {path}")
            current = current[int(index)]
    if not isinstance(current, list) or not all(isinstance(item, dict) for item in current):
        raise ValueError("--sources-path must identify an array of objects")
    return path, current


def locate_sources(case):
    choices = []
    for path, value in iter_nodes(case):
        if isinstance(value, list):
            score = source_score(path, value)
            if score >= 0:
                choices.append((score, len(path), path, value))
    if not choices:
        empty_choices = [(len(path), path, value) for path, value in iter_nodes(case)
                         if isinstance(value, list) and not value and path.rsplit(".", 1)[-1] in EMPTY_LIST_LEAVES]
        if empty_choices:
            _, path, records = min(empty_choices)
            return path, records
        raise ValueError("Cannot locate sources; rerun with --sources-path JSON path")
    _, _, path, records = max(choices, key=lambda item: (item[0], -item[1]))
    return path, records


def unique_source_id(record, index, used):
    base = first_value(record, SOURCE_ID_KEYS) or f"source-{index + 1:03d}"
    source_id = base
    suffix = 2
    while source_id in used:
        source_id = f"{base}#{suffix}"
        suffix += 1
    used.add(source_id)
    return source_id


def parse_year(value):
    text = clean_text(value)
    match = re.search(r"(1[5-9]\d{2}|20\d{2}|21\d{2})", text)
    return int(match.group(1)) if match else None


def build_inventory(case, explicit_path):
    if not isinstance(case, dict):
        raise ValueError("case.json must be a JSON object")
    sources_path, records = resolve_json_path(case, explicit_path) if explicit_path else locate_sources(case)
    used = set()
    inventory = []
    for index, record in enumerate(records):
        source_id = unique_source_id(record, index, used)
        title = first_value(record, TITLE_KEYS)
        inventory.append({
            "source_id": source_id,
            "input_id": first_value(record, SOURCE_ID_KEYS) or source_id,
            "input_index": index + 1,
            "source_path": f"{sources_path}[{index}]",
            "title": title,
            "year": parse_year(first_value(record, YEAR_KEYS)),
            "year_raw": first_value(record, YEAR_KEYS),
            "year_basis": first_value(record, ("year_basis", "date_basis", "publication_stage")),
            "doi": first_value(record, ("doi", "DOI")),
            "url": first_value(record, ("url", "link")),
            "metadata_missing": [field for field, keys in (("title", TITLE_KEYS), ("text", TEXT_KEYS), ("year", YEAR_KEYS))
                               if not first_value(record, keys)],
            "original": record,
        })
    case_id = clean_text(case.get("case_id")) or clean_text(case.get("id"))
    return {
        "case_id": case_id,
        "sources_path": sources_path,
        "sources_path_is_explicit": bool(explicit_path),
        "sources_verified": False,
        "source_count": len(inventory),
        "output_contract": case.get("output_contract"),
        "records": inventory,
    }


def command_extract(args):
    case = read_json(args.case)
    inventory = build_inventory(case, args.sources_path)
    write_json(args.out + "/inventory.json", inventory)
    emit({"status": "extracted", "requires_source_verification": True, "case_id": inventory["case_id"],
          "sources_path": inventory["sources_path"], "source_count": inventory["source_count"],
          "inventory": args.out + "/inventory.json"})


def field_strings(value, field, path="$"):
    found = []
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}"
            if key == field and isinstance(child, str):
                found.append((child_path, child))
            found.extend(field_strings(child, field, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(field_strings(child, field, f"{path}[{index}]"))
    return found


def quote_error(record, proof, label):
    """Return an error message unless proof quotes the record verbatim in a declared field."""
    if not isinstance(proof, dict):
        return f"{label}: evidence item is not an object"
    field = proof.get("field")
    quote = proof.get("quote")
    if not isinstance(field, str) or not field.strip():
        return f"{label}: evidence field must be a non-empty string"
    if not isinstance(quote, str) or not quote.strip():
        return f"{label}: empty evidence quote"
    matches = field_strings(record["original"], field)
    if not matches:
        return f"{label}: field {field!r} does not exist in source {record['source_id']}"
    if not any(quote in source for _, source in matches):
        return f"{label}: quote not found verbatim in field {field!r} of source {record['source_id']}"
    return None


NEGATION_CUES = (
    "不声称", "不宣称", "未声称", "不得声称", "不能声称", "不要声称", "不意味着",
    "并非", "不构成", "避免声称", "不保证", "不代表",
    "no claim of", "not claim", "does not claim", "without claiming", "never claim", "not a claim",
)


def scan_banned(text):
    """Return banned absolute claims, ignoring occurrences explicitly negated in context."""
    if not isinstance(text, str):
        return []
    folded = text.casefold()
    hits = []
    for phrase in BANNED_CLAIMS:
        needle = phrase.casefold()
        start = 0
        while True:
            index = folded.find(needle, start)
            if index < 0:
                break
            prefix = folded[:index]
            boundary = max([prefix.rfind(ch) for ch in "。；;！!？?\n，,"] + [prefix.rfind("但"), prefix.rfind(" but ")])
            window = prefix[boundary + 1:]
            if not any(cue in window for cue in NEGATION_CUES):
                hits.append(phrase)
                break
            start = index + len(needle)
    return hits


def require_text(errors, value, label):
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{label}: non-empty text required")
        return False
    return True


def require_list(errors, value, label, min_items=0):
    if not isinstance(value, list) or len(value) < min_items:
        errors.append(f"{label}: array with at least {min_items} item(s) required")
        return False
    return True


def unique_ids(errors, items, key, label):
    seen = set()
    ok = True
    for item in items:
        if not isinstance(item, dict):
            errors.append(f"{label}: entry is not an object")
            ok = False
            continue
        ident = clean_text(item.get(key))
        if not ident:
            errors.append(f"{label}: missing {key}")
            ok = False
        elif ident in seen:
            errors.append(f"{label}: duplicate {key} {ident!r}")
            ok = False
        seen.add(ident)
    return ok


def gate_verified(inventory):
    if inventory.get("sources_verified") is not True:
        emit({"status": "invalid", "errors": [
            "sources_verified must be true after comparing sources_path, every source id and the total count with the actual input"]}, 1)


def by_id(inventory):
    return {item["source_id"]: item for item in inventory["records"]}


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
            branches = schema[keyword]
            matches = 0
            if isinstance(branches, list):
                for branch in branches:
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
        elif isinstance(items, list):
            for index, child_schema in enumerate(items[:len(value)]):
                validate_schema(value[index], child_schema, f"{path}[{index}]", errors, root)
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
                for key in set(value) - set(properties):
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


def check_contract(result, inventory, errors, warnings):
    contract = inventory.get("output_contract")
    if isinstance(contract, dict) and any(key in contract for key in ("type", "properties", "required", "items", "$ref", "oneOf", "anyOf", "allOf")):
        validate_schema(result, contract, "$", errors)
    elif isinstance(contract, dict):
        warnings.append("output_contract is not machine-readable JSON Schema; manually verify every original field and nested type")
    else:
        warnings.append("no machine-readable output_contract; manually verify every original required field")


def check_common(result, inventory, errors, warnings):
    if not isinstance(result, dict):
        errors.append("result.json must contain a JSON object")
        return False
    if "case_id" not in result:
        errors.append("missing case_id")
    elif inventory["case_id"] and result["case_id"] != inventory["case_id"]:
        errors.append("case_id does not match input")
    status = result.get("status", result.get("run_status"))
    if not clean_text(status):
        errors.append("missing honest status field")
    elif clean_text(status).casefold() in {"partial", "incomplete", "failed", "running", "pending"}:
        errors.append("partial or unfinished result cannot pass final delivery check")
    if not any(key in result for key in ("uncertainty", "uncertainties", "limitations")):
        errors.append("result must state uncertainty/limitations explicitly")
    check_contract(result, inventory, errors, warnings)
    return True


def check_traceability(result, inventory, errors):
    result_strings = set(scalar_strings(result))
    for item in inventory["records"]:
        if item["source_id"] not in result_strings and clean_text(item["input_id"]) not in result_strings:
            errors.append(f"result.json has no traceable identifier for source {item['source_id']}")


def add_extract_parser(subparsers):
    parser = subparsers.add_parser("extract")
    parser.add_argument("--case", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--sources-path")
    parser.set_defaults(func=command_extract)
    return parser


def finish(errors, warnings, extra=None):
    status = "invalid" if errors else "checked_with_warnings" if warnings else "checked"
    payload = {"status": status, "error_count": len(errors), "errors": errors[:60], "warnings": warnings}
    if extra:
        payload.update(extra)
    emit(payload, 1 if errors else 0)


def main_error_wrapper(args):
    try:
        args.func(args)
    except SystemExit:
        raise
    except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError) as error:
        emit({"status": "error", "message": str(error)}, 2)


# ---------------------------------------------------------------------------
# Research topic & novelty assessment: testable problem definition, comparison
# matrix, coverage-checked novelty claims, premise-bound feasibility, conflicts.
# ---------------------------------------------------------------------------

NOVELTY_TYPES = {"method", "data", "application_transfer", "conclusion_correction"}
NOVELTY_VERDICTS = {"covered", "partial", "novel_within_snapshot", "undetermined"}
PREMISE_STATUSES = {"supported", "assumed", "unknown"}
FEASIBILITY_VERDICTS = {"feasible", "feasible_with_conditions", "not_feasible", "undetermined"}
COMPARISON_DIMENSIONS = ("task", "method", "data", "evaluation", "conclusion")
PROBLEM_FIELDS = ("object", "variables", "baseline", "expected_outcome", "falsifiable_condition", "statement")
SCOPE_STATEMENT = "评估仅针对本次有限输入快照；新颖性与可行性结论不越过证据范围，不声称全局首创。"


def validate_assessment(inventory, assessment):
    errors = []
    records = by_id(inventory)
    if not isinstance(assessment, dict):
        return ["assessment must be a JSON object"], {}
    problem = assessment.get("problem_definition")
    if not isinstance(problem, dict):
        errors.append("assessment.problem_definition must be an object")
        problem = {}
    for field in PROBLEM_FIELDS:
        require_text(errors, problem.get(field), f"problem_definition.{field}")
    sections = {}
    for name in ("comparison", "novelty_claims", "conflicts", "unused_sources"):
        value = assessment.get(name)
        if not isinstance(value, list):
            errors.append(f"assessment.{name} must be an array (use [] when empty)")
            value = []
        sections[name] = value
    feasibility = assessment.get("feasibility")
    if not isinstance(feasibility, dict):
        errors.append("assessment.feasibility must be an object")
        feasibility = {}
    if errors and not sections["comparison"] and not feasibility:
        return errors, {}

    unique_ids(errors, sections["comparison"], "source_id", "comparison")
    unique_ids(errors, sections["novelty_claims"], "claim_id", "novelty_claims")
    unique_ids(errors, sections["conflicts"], "conflict_id", "conflicts")
    compared = set()
    comparison_by_id = {}
    for item in sections["comparison"]:
        if not isinstance(item, dict):
            continue
        source_id = clean_text(item.get("source_id"))
        if source_id not in records:
            errors.append(f"comparison: unknown source_id {source_id!r} (fabricated prior work rejected)")
            continue
        compared.add(source_id)
        comparison_by_id[source_id] = item
        dimensions = item.get("dimensions")
        if not isinstance(dimensions, dict):
            errors.append(f"comparison {source_id}.dimensions must be an object")
        else:
            for dimension in COMPARISON_DIMENSIONS:
                require_text(errors, dimensions.get(dimension), f"comparison {source_id}.dimensions.{dimension} (use '原文未报告' when absent)")
        if not isinstance(item.get("comparable"), bool):
            errors.append(f"comparison {source_id}.comparable must be boolean")
        require_text(errors, item.get("reason"), f"comparison {source_id}.reason (why comparable or not)")
        evidence = item.get("evidence")
        if not require_list(errors, evidence, f"comparison {source_id}.evidence", 1):
            evidence = []
        for proof in evidence:
            problem_quote = quote_error(records[source_id], proof, f"comparison {source_id}")
            if problem_quote:
                errors.append(problem_quote)

    def check_proofs(proofs, label, require_known=True):
        sources = set()
        if not isinstance(proofs, list):
            errors.append(f"{label}: evidence must be an array")
            return sources
        for proof in proofs:
            if not isinstance(proof, dict):
                errors.append(f"{label}: evidence item is not an object")
                continue
            source_id = clean_text(proof.get("source_id"))
            if source_id not in records:
                if require_known:
                    errors.append(f"{label}: unknown source_id {source_id!r} (fabricated references rejected)")
                continue
            sources.add(source_id)
            problem_quote = quote_error(records[source_id], proof, label)
            if problem_quote:
                errors.append(problem_quote)
        return sources

    for item in sections["novelty_claims"]:
        if not isinstance(item, dict):
            continue
        ident = clean_text(item.get("claim_id"))
        require_text(errors, item.get("text"), f"novelty claim {ident}.text")
        for phrase in scan_banned(item.get("text")):
            errors.append(f"novelty claim {ident}: unsupported absolute claim {phrase!r}; snapshot novelty must stay bounded")
        if item.get("type") not in NOVELTY_TYPES:
            errors.append(f"novelty claim {ident}: type must be one of {sorted(NOVELTY_TYPES)}")
        verdict = item.get("verdict")
        if verdict not in NOVELTY_VERDICTS:
            errors.append(f"novelty claim {ident}: verdict must be one of {sorted(NOVELTY_VERDICTS)}")
        if not isinstance(item.get("uncertainty"), str):
            errors.append(f"novelty claim {ident}.uncertainty must be a string")
        covered_by = item.get("covered_by")
        nearest = item.get("nearest_work_ids")
        if verdict in {"covered", "partial"}:
            if not require_list(errors, covered_by, f"novelty claim {ident}.covered_by", 1):
                covered_by = []
            check_proofs(covered_by, f"novelty claim {ident}")
            require_text(errors, item.get("boundary"), f"novelty claim {ident}.boundary (what exactly is already covered)")
        elif verdict == "novel_within_snapshot":
            if not require_list(errors, nearest, f"novelty claim {ident}.nearest_work_ids", 1):
                nearest = []
            for source_id in nearest:
                if source_id not in comparison_by_id:
                    errors.append(f"novelty claim {ident}: nearest work {source_id!r} must be in the comparison matrix")
            require_text(errors, item.get("boundary"), f"novelty claim {ident}.boundary (how the claim differs from nearest work)")
        elif verdict == "undetermined":
            require_text(errors, item.get("uncertainty"), f"novelty claim {ident}.uncertainty (what evidence is missing)")
        if inventory["source_count"] == 0 and verdict in {"covered", "partial", "novel_within_snapshot"}:
            errors.append(f"novelty claim {ident}: no sources provided; verdict must be undetermined")

    premises = feasibility.get("premises")
    if not require_list(errors, premises, "feasibility.premises", 1):
        premises = []
    unique_ids(errors, premises, "premise_id", "premises")
    statuses = set()
    for premise in premises:
        if not isinstance(premise, dict):
            continue
        ident = clean_text(premise.get("premise_id"))
        require_text(errors, premise.get("text"), f"premise {ident}.text")
        status = premise.get("status")
        if status not in PREMISE_STATUSES:
            errors.append(f"premise {ident}: status must be supported/assumed/unknown")
            continue
        statuses.add(status)
        if status == "supported":
            evidence = premise.get("evidence")
            if not require_list(errors, evidence, f"premise {ident}.evidence", 1):
                evidence = []
            check_proofs(evidence, f"premise {ident}")
        elif inventory["source_count"] == 0 and status == "supported":
            errors.append(f"premise {ident}: no sources provided; cannot be supported")
    verdict = feasibility.get("verdict")
    if verdict not in FEASIBILITY_VERDICTS:
        errors.append(f"feasibility.verdict must be one of {sorted(FEASIBILITY_VERDICTS)}")
    else:
        if "assumed" in statuses and verdict == "feasible":
            errors.append("feasibility: assumed premises exist; verdict cannot be unconditional 'feasible'")
        if "unknown" in statuses and verdict not in {"undetermined", "feasible_with_conditions"}:
            errors.append("feasibility: unknown premises exist; verdict must be undetermined or feasible_with_conditions")
        if verdict == "feasible_with_conditions":
            conditions = feasibility.get("conditions")
            if not isinstance(conditions, list) or not conditions or not all(clean_text(entry) for entry in conditions):
                errors.append("feasibility: feasible_with_conditions requires non-empty conditions")
        if verdict in {"feasible", "feasible_with_conditions"}:
            risks = feasibility.get("risks")
            if not isinstance(risks, list) or not risks or not all(clean_text(entry) for entry in risks):
                errors.append("feasibility: a positive verdict requires explicit failure risks")
    require_text(errors, feasibility.get("rationale"), "feasibility.rationale")

    for item in sections["conflicts"]:
        if not isinstance(item, dict):
            continue
        ident = clean_text(item.get("conflict_id"))
        require_text(errors, item.get("topic"), f"conflict {ident}.topic")
        if item.get("status") not in {"resolved", "unresolved"}:
            errors.append(f"conflict {ident}: status must be resolved/unresolved")
        require_text(errors, item.get("resolution"), f"conflict {ident}.resolution")
        sources = check_proofs(item.get("evidence"), f"conflict {ident}")
        if len(sources) < 2:
            errors.append(f"conflict {ident}: needs evidence from at least two distinct sources")

    unused_seen = set()
    for item in sections["unused_sources"]:
        if not isinstance(item, dict):
            continue
        source_id = clean_text(item.get("source_id"))
        if source_id not in records:
            errors.append(f"unused_sources: unknown source {source_id!r}")
        if source_id in unused_seen:
            errors.append(f"unused_sources: duplicate source {source_id!r}")
        unused_seen.add(source_id)
        require_text(errors, item.get("reason"), f"unused source {source_id}.reason")
    unaccounted = sorted(set(records) - compared - unused_seen)
    if unaccounted:
        errors.append("sources neither compared nor explained in unused_sources: " + ", ".join(unaccounted))
    if inventory["source_count"] == 0 and (sections["comparison"] or sections["conflicts"] or sections["unused_sources"]):
        errors.append("empty input cannot have comparison/conflicts/unused_sources; do not fabricate prior work")
    return errors, {"problem_definition": problem, "feasibility": feasibility, **sections}


def command_assess(args):
    inventory = read_json(args.inventory)
    gate_verified(inventory)
    assessment = read_json(args.assessment)
    errors, sections = validate_assessment(inventory, assessment)
    if errors:
        emit({"status": "invalid", "error_count": len(errors), "errors": errors[:60]}, 1)
    audit = {
        "case_id": inventory["case_id"],
        "status": "complete",
        "scope_statement": SCOPE_STATEMENT,
        "summary": {
            "source_count": inventory["source_count"],
            "compared_count": len(sections["comparison"]),
            "novelty_claim_count": len(sections["novelty_claims"]),
            "covered_count": sum(claim.get("verdict") == "covered" for claim in sections["novelty_claims"]),
            "novel_within_snapshot_count": sum(claim.get("verdict") == "novel_within_snapshot" for claim in sections["novelty_claims"]),
            "premise_count": len(sections["feasibility"].get("premises", [])),
            "assumed_premise_count": sum(p.get("status") == "assumed" for p in sections["feasibility"].get("premises", [])),
            "unknown_premise_count": sum(p.get("status") == "unknown" for p in sections["feasibility"].get("premises", [])),
            "conflict_count": len(sections["conflicts"]),
            "feasibility_verdict": sections["feasibility"].get("verdict"),
        },
    }
    audit.update(sections)
    write_json(args.out, audit)
    emit({"status": "ok", "summary": audit["summary"], "audit_output": args.out})


def command_check(args):
    inventory = read_json(args.inventory)
    gate_verified(inventory)
    audit = read_json(args.audit)
    result = read_json(args.result)
    errors, warnings = [], []
    if not check_common(result, inventory, errors, warnings):
        finish(errors, warnings)
    records = by_id(inventory)
    for name in ("problem_definition", "comparison_matrix", "novelty_claims", "feasibility", "conflicts"):
        if name not in result:
            errors.append(f"result missing required section: {name}")
    if errors:
        finish(errors, warnings)
    problem = result.get("problem_definition")
    if not isinstance(problem, dict):
        errors.append("result.problem_definition must be an object")
        problem = {}
    for field in PROBLEM_FIELDS:
        require_text(errors, problem.get(field), f"result problem_definition.{field}")

    def ids_of(entries, key):
        return {clean_text(entry.get(key)) for entry in entries if isinstance(entry, dict)}

    comparison = result.get("comparison_matrix")
    if not isinstance(comparison, list):
        errors.append("result.comparison_matrix must be an array")
        comparison = []
    if ids_of(comparison, "source_id") != ids_of(audit.get("comparison", []), "source_id"):
        errors.append("result.comparison_matrix ids differ from the validated audit")
    comparison_by_id = {clean_text(item.get("source_id")): item for item in audit.get("comparison", []) if isinstance(item, dict)}

    audit_claims = {clean_text(item.get("claim_id")): item for item in audit.get("novelty_claims", []) if isinstance(item, dict)}
    claims = result.get("novelty_claims")
    if not isinstance(claims, list):
        errors.append("result.novelty_claims must be an array")
        claims = []
    if ids_of(claims, "claim_id") != set(audit_claims):
        errors.append("result.novelty_claims ids differ from the validated audit (missing or invented claims)")
    for entry in claims:
        if not isinstance(entry, dict):
            continue
        ident = clean_text(entry.get("claim_id"))
        audited = audit_claims.get(ident)
        if audited is None:
            continue
        if entry.get("verdict") != audited.get("verdict"):
            errors.append(f"result novelty claim {ident}: verdict differs from audited assessment")
        if entry.get("type") != audited.get("type"):
            errors.append(f"result novelty claim {ident}: type differs from audited assessment")
        for phrase in scan_banned(entry.get("text")):
            errors.append(f"result novelty claim {ident}: unsupported absolute claim {phrase!r}")
        entry_strings = scalar_strings(entry)
        quotes = [proof.get("quote", "") for proof in audited.get("covered_by", []) if isinstance(proof, dict)]
        if not quotes and audited.get("verdict") == "novel_within_snapshot":
            for source_id in audited.get("nearest_work_ids", []):
                comparison_item = comparison_by_id.get(source_id, {})
                quotes.extend(proof.get("quote", "") for proof in comparison_item.get("evidence", []) if isinstance(proof, dict))
        if quotes and not any(any(quote and quote in text for text in entry_strings) for quote in quotes):
            errors.append(f"result novelty claim {ident}: no verbatim input quote back-linked in the entry")
        if audited.get("verdict") == "undetermined" and not clean_text(entry.get("uncertainty")):
            errors.append(f"result novelty claim {ident}: undetermined verdict must state missing evidence")

    feasibility = result.get("feasibility")
    if not isinstance(feasibility, dict):
        errors.append("result.feasibility must be an object")
        feasibility = {}
    audited_feasibility = audit.get("feasibility", {})
    if feasibility.get("verdict") != audited_feasibility.get("verdict"):
        errors.append("result feasibility verdict differs from audited assessment")
    audited_premises = {clean_text(item.get("premise_id")): item for item in audited_feasibility.get("premises", []) if isinstance(item, dict)}
    premises = feasibility.get("premises")
    if not isinstance(premises, list):
        errors.append("result.feasibility.premises must be an array")
        premises = []
    if ids_of(premises, "premise_id") != set(audited_premises):
        errors.append("result feasibility premises differ from the audited assessment")
    statuses = set()
    for entry in premises:
        if not isinstance(entry, dict):
            continue
        ident = clean_text(entry.get("premise_id"))
        audited = audited_premises.get(ident)
        if audited is None:
            continue
        if entry.get("status") != audited.get("status"):
            errors.append(f"result premise {ident}: status differs from audited assessment")
        statuses.add(entry.get("status"))
        if audited.get("status") == "supported":
            entry_strings = scalar_strings(entry)
            quotes = [proof.get("quote", "") for proof in audited.get("evidence", []) if isinstance(proof, dict)]
            if not any(any(quote and quote in text for text in entry_strings) for quote in quotes):
                errors.append(f"result premise {ident}: supported premise without verbatim evidence")
    if "assumed" in statuses and feasibility.get("verdict") == "feasible":
        errors.append("result feasibility: assumed premises cannot yield unconditional 'feasible'")
    if "unknown" in statuses and feasibility.get("verdict") not in {"undetermined", "feasible_with_conditions"}:
        errors.append("result feasibility: unknown premises require undetermined or conditional verdict")
    for phrase in scan_banned(feasibility.get("rationale")):
        errors.append(f"result feasibility rationale: unsupported absolute claim {phrase!r}")

    audit_conflicts = {clean_text(item.get("conflict_id")) for item in audit.get("conflicts", []) if isinstance(item, dict)}
    conflicts = result.get("conflicts")
    if not isinstance(conflicts, list):
        errors.append("result.conflicts must be an array")
        conflicts = []
    if ids_of(conflicts, "conflict_id") != audit_conflicts:
        errors.append("result.conflicts ids differ from the validated audit")
    check_traceability(result, inventory, errors)
    finish(errors, warnings)


def main():
    parser = argparse.ArgumentParser(description="Topic definition, prior-work comparison, novelty coverage and premise-bound feasibility")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_extract_parser(subparsers)
    assess = subparsers.add_parser("assess")
    assess.add_argument("--inventory", required=True)
    assess.add_argument("--assessment", required=True)
    assess.add_argument("--out", required=True)
    assess.set_defaults(func=command_assess)
    check = subparsers.add_parser("check")
    check.add_argument("--inventory", required=True)
    check.add_argument("--audit", required=True)
    check.add_argument("--result", required=True)
    check.set_defaults(func=command_check)
    main_error_wrapper(parser.parse_args())


if __name__ == "__main__":
    main()
