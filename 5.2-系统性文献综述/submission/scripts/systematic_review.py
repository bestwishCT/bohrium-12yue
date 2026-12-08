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
# Systematic review: frozen protocol, two-round screening with clause-bound
# exclusion reasons, anchored quality appraisal, evidence-bound synthesis.
# ---------------------------------------------------------------------------

from fractions import Fraction

ROUND1_DECISIONS = {"include", "exclude"}
ROUND2_DECISIONS = {"include", "exclude", "pending", "not_applicable"}
CLAIM_KINDS = {"finding", "conflict", "gap"}
SCOPE_STATEMENT_DEFAULT = "本综述仅覆盖输入快照与已记录检索；不声称全局召回或无遗漏。"


def protocol_hash(protocol):
    frozen = {key: protocol.get(key) for key in ("searches", "criteria", "quality_scale", "conflict_rule")}
    return hashlib.sha256(json.dumps(frozen, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def validate_protocol(protocol):
    errors = []
    if not isinstance(protocol, dict):
        return ["protocol must be a JSON object"], {}
    require_text(errors, protocol.get("research_question"), "protocol.research_question")
    require_text(errors, protocol.get("version"), "protocol.version")
    require_text(errors, protocol.get("conflict_rule"), "protocol.conflict_rule (how include/exclude conflicts are resolved)")
    searches = protocol.get("searches")
    if not require_list(errors, searches, "protocol.searches", 1):
        searches = []
    for index, search in enumerate(searches, 1):
        label = f"search #{index}"
        if not isinstance(search, dict):
            errors.append(f"{label}: not an object")
            continue
        for key in ("database", "fields", "query", "intent"):
            require_text(errors, search.get(key), f"{label}.{key}")
        for key in ("date_range", "language_limits"):
            if not isinstance(search.get(key), str):
                errors.append(f"{label}.{key} must be a string (use 'none' when unrestricted)")
        if not isinstance(search.get("executed"), bool):
            errors.append(f"{label}.executed must be boolean")
        elif search["executed"]:
            require_text(errors, search.get("search_date"), f"{label}.search_date (required for executed searches)")
    criteria = protocol.get("criteria")
    if not require_list(errors, criteria, "protocol.criteria", 2):
        criteria = []
    unique_ids(errors, criteria, "clause_id", "criteria")
    priorities = set()
    kinds = set()
    for clause in criteria:
        if not isinstance(clause, dict):
            continue
        ident = clean_text(clause.get("clause_id"))
        if clause.get("type") not in {"include", "exclude"}:
            errors.append(f"clause {ident}: type must be include/exclude")
        kinds.add(clause.get("type"))
        require_text(errors, clause.get("rule"), f"clause {ident}.rule")
        priority = clause.get("priority")
        if not isinstance(priority, int) or isinstance(priority, bool) or priority < 1:
            errors.append(f"clause {ident}: priority must be an integer >= 1")
        elif priority in priorities:
            errors.append(f"clause {ident}: duplicate priority {priority}; priorities must be distinct for conflict resolution")
        priorities.add(priority)
    if criteria and not {"include", "exclude"} <= kinds:
        errors.append("criteria must contain at least one include and one exclude clause")
    scale = protocol.get("quality_scale")
    if not isinstance(scale, dict):
        errors.append("protocol.quality_scale must be an object")
        scale = {}
    dimensions = scale.get("dimensions")
    if not require_list(errors, dimensions, "quality_scale.dimensions", 2):
        dimensions = []
    names = set()
    for dimension in dimensions:
        if not isinstance(dimension, dict):
            continue
        name = clean_text(dimension.get("name"))
        if not name or name in names:
            errors.append(f"quality dimension {name!r}: missing or duplicate name")
        names.add(name)
        require_text(errors, dimension.get("anchor_low"), f"dimension {name}.anchor_low")
        require_text(errors, dimension.get("anchor_high"), f"dimension {name}.anchor_high")
    lo, hi = scale.get("score_min"), scale.get("score_max")
    if not isinstance(lo, int) or isinstance(lo, bool) or not isinstance(hi, int) or isinstance(hi, bool) or lo >= hi:
        errors.append("quality_scale.score_min/score_max must be integers with min < max")
    return errors, {"scale": scale, "criteria": {clean_text(c.get("clause_id")): c for c in criteria if isinstance(c, dict)}}


def load_protocol(path, errors):
    protocol = read_json(path)
    protocol_errors, info = validate_protocol(protocol)
    errors.extend(f"protocol: {message}" for message in protocol_errors)
    return protocol, info


def validate_screening(inventory, protocol, info, screening):
    errors = []
    records = by_id(inventory)
    if not isinstance(screening, list):
        return ["screening must be a JSON array"], {}
    unique_ids(errors, screening, "source_id", "screening")
    seen = set()
    included, pending, excluded = [], [], []
    counts = {"identified": len(records), "round1_excluded": 0, "round2_excluded": 0, "pending": 0, "included": 0}
    for item in screening:
        if not isinstance(item, dict):
            continue
        source_id = clean_text(item.get("source_id"))
        if source_id not in records:
            errors.append(f"screening: unknown source_id {source_id!r}")
            continue
        seen.add(source_id)
        record = records[source_id]
        round1 = item.get("round1")
        round2 = item.get("round2")
        if not isinstance(round1, dict) or not isinstance(round2, dict):
            errors.append(f"{source_id}: round1 and round2 objects required")
            continue
        decision1 = round1.get("decision")
        if decision1 not in ROUND1_DECISIONS:
            errors.append(f"{source_id}: round1.decision must be include/exclude")
            continue
        require_text(errors, round1.get("reason"), f"{source_id}.round1.reason")
        if decision1 == "exclude":
            clause = info["criteria"].get(clean_text(round1.get("clause_id")))
            if clause is None or clause.get("type") != "exclude":
                errors.append(f"{source_id}: round1 exclusion must cite an exclude clause_id from the protocol")
            problem = quote_error(record, round1, f"{source_id}.round1")
            if problem:
                errors.append(problem)
            counts["round1_excluded"] += 1
            excluded.append({"source_id": source_id, "round": 1, "clause_id": round1.get("clause_id"), "reason": round1.get("reason")})
            if round2.get("decision") != "not_applicable":
                errors.append(f"{source_id}: round1-excluded record must be not_applicable in round2")
            continue
        decision2 = round2.get("decision")
        if decision2 not in ROUND2_DECISIONS - {"not_applicable"}:
            errors.append(f"{source_id}: round2.decision must be include/exclude/pending for round1-included records")
            continue
        require_text(errors, round2.get("reason"), f"{source_id}.round2.reason")
        if decision2 == "include":
            clause = info["criteria"].get(clean_text(round2.get("clause_id")))
            if clause is None or clause.get("type") != "include":
                errors.append(f"{source_id}: round2 inclusion must cite an include clause_id from the protocol")
            if round2.get("fulltext_available") is not True:
                errors.append(f"{source_id}: round2 include requires fulltext_available=true (no inclusion on title alone)")
            problem = quote_error(record, round2, f"{source_id}.round2")
            if problem:
                errors.append(problem)
            counts["included"] += 1
            included.append(source_id)
        elif decision2 == "exclude":
            clause = info["criteria"].get(clean_text(round2.get("clause_id")))
            if clause is None or clause.get("type") != "exclude":
                errors.append(f"{source_id}: round2 exclusion must cite an exclude clause_id from the protocol")
            problem = quote_error(record, round2, f"{source_id}.round2")
            if problem:
                errors.append(problem)
            counts["round2_excluded"] += 1
            excluded.append({"source_id": source_id, "round": 2, "clause_id": round2.get("clause_id"), "reason": round2.get("reason")})
        else:
            require_text(errors, round2.get("gap"), f"{source_id}.round2.gap (pending must state the missing information)")
            counts["pending"] += 1
            pending.append(source_id)
    missing = sorted(set(records) - seen)
    if missing:
        errors.append("missing screening decisions: " + ", ".join(missing))
    order = {item["source_id"]: item["input_index"] for item in inventory["records"]}
    included.sort(key=lambda source_id: order[source_id])
    return errors, {"counts": counts, "included_ids": included, "pending_ids": sorted(pending, key=lambda s: order[s]), "excluded": excluded}


def command_screen(args):
    inventory = read_json(args.inventory)
    gate_verified(inventory)
    errors = []
    protocol, info = load_protocol(args.protocol, errors)
    screening = read_json(args.screening)
    validation_errors, outcome = validate_screening(inventory, protocol, info, screening)
    errors.extend(validation_errors)
    if errors:
        emit({"status": "invalid", "error_count": len(errors), "errors": errors[:60]}, 1)
    audit = {
        "case_id": inventory["case_id"],
        "status": "complete",
        "protocol_version": protocol.get("version"),
        "protocol_hash": protocol_hash(protocol),
        "flow": outcome["counts"],
        "included_ids": outcome["included_ids"],
        "pending_ids": outcome["pending_ids"],
        "excluded": outcome["excluded"],
        "screening_records": screening,
    }
    write_json(args.out, audit)
    emit({"status": "ok", "flow": audit["flow"], "included_ids": audit["included_ids"], "screening_output": args.out})


def computed_grade(scores, scale):
    total = sum(scores.values())
    count = len(scores)
    lo, hi = scale["score_min"], scale["score_max"]
    mean = Fraction(total, count)
    span = hi - lo
    if mean >= lo + Fraction(span * 5, 6):
        return "high"
    if mean >= lo + Fraction(span, 2):
        return "moderate"
    return "low"


def validate_quality(inventory, protocol, info, screening_audit, quality):
    errors = []
    records = by_id(inventory)
    if protocol_hash(protocol) != screening_audit.get("protocol_hash"):
        errors.append("protocol changed after screening (hash mismatch); re-screen under the new version or record a formal amendment")
    included = set(screening_audit.get("included_ids", []))
    if not isinstance(quality, list):
        return ["quality must be a JSON array"]
    unique_ids(errors, quality, "source_id", "quality")
    scale = info["scale"]
    names = [clean_text(d.get("name")) for d in scale.get("dimensions", []) if isinstance(d, dict)]
    seen = set()
    for item in quality:
        if not isinstance(item, dict):
            continue
        source_id = clean_text(item.get("source_id"))
        if source_id not in records:
            errors.append(f"quality: unknown source_id {source_id!r}")
            continue
        if source_id not in included:
            errors.append(f"quality: {source_id} is not in the included set; only included studies are appraised")
        seen.add(source_id)
        scores = item.get("scores")
        if not isinstance(scores, dict) or set(scores) != set(names):
            errors.append(f"quality {source_id}: scores must cover exactly the protocol dimensions {names}")
        else:
            valid = True
            for name, value in scores.items():
                if not isinstance(value, int) or isinstance(value, bool) or not scale["score_min"] <= value <= scale["score_max"]:
                    errors.append(f"quality {source_id}: scores.{name} must be integer {scale['score_min']}..{scale['score_max']}")
                    valid = False
            if valid:
                expected = computed_grade(scores, scale)
                if item.get("grade") != expected:
                    errors.append(f"quality {source_id}: grade must equal the computed grade {expected!r} from the declared rule")
                item["computed_grade"] = expected
        evidence = item.get("evidence")
        if not require_list(errors, evidence, f"quality {source_id}.evidence", 1):
            evidence = []
        for proof in evidence:
            problem = quote_error(records[source_id], proof, f"quality {source_id}")
            if problem:
                errors.append(problem)
        require_text(errors, item.get("note"), f"quality {source_id}.note (how the grade affects conclusions)")
    missing = sorted(included - seen)
    if missing:
        errors.append("included studies without quality appraisal: " + ", ".join(missing))
    return errors


def command_quality(args):
    inventory = read_json(args.inventory)
    gate_verified(inventory)
    errors = []
    protocol, info = load_protocol(args.protocol, errors)
    if errors:
        emit({"status": "invalid", "error_count": len(errors), "errors": errors[:60]}, 1)
    screening_audit = read_json(args.screening)
    quality = read_json(args.quality)
    errors.extend(validate_quality(inventory, protocol, info, screening_audit, quality))
    if errors:
        emit({"status": "invalid", "error_count": len(errors), "errors": errors[:60]}, 1)
    audit = {"case_id": inventory["case_id"], "protocol_hash": protocol_hash(protocol), "assessments": quality}
    write_json(args.out, audit)
    emit({"status": "ok", "appraised_count": len(quality), "quality_output": args.out})


def validate_synthesis(inventory, screening_audit, synthesis):
    errors = []
    records = by_id(inventory)
    included = set(screening_audit.get("included_ids", []))
    if not isinstance(synthesis, dict):
        return ["synthesis must be a JSON object"], {}
    claims = synthesis.get("claims")
    if not require_list(errors, claims, "synthesis.claims", 1 if included else 0):
        claims = []
    unique_ids(errors, claims, "claim_id", "claims")
    if included and not claims:
        errors.append("included studies exist but synthesis has no claims")
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        ident = clean_text(claim.get("claim_id"))
        require_text(errors, claim.get("text"), f"claim {ident}.text")
        for phrase in scan_banned(claim.get("text")):
            errors.append(f"claim {ident}: unsupported absolute claim {phrase!r} on a finite snapshot")
        kind = claim.get("kind")
        if kind not in CLAIM_KINDS:
            errors.append(f"claim {ident}: kind must be finding/conflict/gap")
        evidence = claim.get("evidence")
        if not require_list(errors, evidence, f"claim {ident}.evidence", 1):
            evidence = []
        sources = set()
        for proof in evidence:
            if not isinstance(proof, dict):
                continue
            source_id = clean_text(proof.get("source_id"))
            if source_id not in records:
                errors.append(f"claim {ident}: unknown source_id {source_id!r} (fabricated references rejected)")
                continue
            if source_id not in included:
                errors.append(f"claim {ident}: source {source_id} is excluded/pending and cannot support a claim")
            sources.add(source_id)
            problem = quote_error(records[source_id], proof, f"claim {ident}")
            if problem:
                errors.append(problem)
        if kind == "conflict" and len(sources) < 2:
            errors.append(f"claim {ident}: conflict claim needs evidence from at least two distinct included sources")
        if kind == "gap":
            require_text(errors, claim.get("search_scope"), f"claim {ident}.search_scope (bounded exclusion basis, not a search miss)")
        if kind == "finding":
            require_text(errors, claim.get("quality_note"), f"claim {ident}.quality_note (how appraisal grades affect this claim)")
        if not isinstance(claim.get("uncertainty"), str):
            errors.append(f"claim {ident}.uncertainty must be a string")
    flow = synthesis.get("flow")
    if flow != screening_audit.get("flow"):
        errors.append("synthesis.flow does not match the recomputed screening flow; counts must be traceable")
    require_text(errors, synthesis.get("scope_statement"), "synthesis.scope_statement")
    for phrase in scan_banned(synthesis.get("scope_statement")):
        errors.append(f"scope_statement: unsupported absolute claim {phrase!r}")
    return errors, {"claims": claims}


def command_synthesize(args):
    inventory = read_json(args.inventory)
    gate_verified(inventory)
    screening_audit = read_json(args.screening)
    quality_audit = read_json(args.quality)
    errors = []
    if quality_audit.get("protocol_hash") != screening_audit.get("protocol_hash"):
        errors.append("quality appraisal and screening use different protocol versions")
    synthesis = read_json(args.synthesis)
    validation_errors, outcome = validate_synthesis(inventory, screening_audit, synthesis)
    errors.extend(validation_errors)
    if errors:
        emit({"status": "invalid", "error_count": len(errors), "errors": errors[:60]}, 1)
    audit = {
        "case_id": inventory["case_id"],
        "status": "complete",
        "protocol_version": screening_audit.get("protocol_version"),
        "protocol_hash": screening_audit.get("protocol_hash"),
        "flow": screening_audit.get("flow"),
        "included_ids": screening_audit.get("included_ids"),
        "pending_ids": screening_audit.get("pending_ids"),
        "excluded": screening_audit.get("excluded"),
        "claims": outcome["claims"],
        "scope_statement": synthesis.get("scope_statement"),
        "summary": {"claim_count": len(outcome["claims"]),
                    "conflict_count": sum(claim.get("kind") == "conflict" for claim in outcome["claims"]),
                    "gap_count": sum(claim.get("kind") == "gap" for claim in outcome["claims"])},
    }
    write_json(args.out, audit)
    emit({"status": "ok", "summary": audit["summary"], "review_output": args.out})


def command_check(args):
    inventory = read_json(args.inventory)
    gate_verified(inventory)
    screening_audit = read_json(args.screening)
    quality_audit = read_json(args.quality)
    review_audit = read_json(args.review)
    result = read_json(args.result)
    errors, warnings = [], []
    if not check_common(result, inventory, errors, warnings):
        finish(errors, warnings)
    records = by_id(inventory)
    for name in ("protocol_version", "protocol_hash", "flow", "screening_records", "included_records", "quality_assessments", "claims"):
        if name not in result:
            errors.append(f"result missing required section: {name}")
    if errors:
        finish(errors, warnings)
    if result.get("protocol_hash") != screening_audit.get("protocol_hash"):
        errors.append("result protocol_hash does not match the frozen screening protocol")
    if result.get("flow") != screening_audit.get("flow"):
        errors.append("result flow counts do not match the recomputed screening flow")
    screening_by_id = {clean_text(item.get("source_id")): item for item in screening_audit.get("screening_records", []) if isinstance(item, dict)}
    entries = result.get("screening_records")
    if not isinstance(entries, list):
        errors.append("result.screening_records must be an array")
        entries = []
    result_screening_ids = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        source_id = clean_text(entry.get("source_id"))
        result_screening_ids.add(source_id)
        audited = screening_by_id.get(source_id)
        if audited is None:
            errors.append(f"result.screening_records: unknown source {source_id!r}")
            continue
        for round_name in ("round1", "round2"):
            got = entry.get(round_name, {}).get("decision") if isinstance(entry.get(round_name), dict) else None
            if got != audited.get(round_name, {}).get("decision"):
                errors.append(f"result screening decision mismatch for {source_id} {round_name}")
    if result_screening_ids != set(screening_by_id):
        errors.append(f"result.screening_records covers {len(result_screening_ids)} of {len(screening_by_id)} sources")
    included_entries = result.get("included_records")
    included_ids = set()
    if isinstance(included_entries, list):
        for entry in included_entries:
            included_ids.add(clean_text(entry.get("source_id")) if isinstance(entry, dict) else clean_text(entry))
    else:
        errors.append("result.included_records must be an array")
    if included_ids != set(screening_audit.get("included_ids", [])):
        errors.append("result.included_records differ from the validated included set")
    quality_by_id = {clean_text(item.get("source_id")): item for item in quality_audit.get("assessments", []) if isinstance(item, dict)}
    assessments = result.get("quality_assessments")
    if not isinstance(assessments, list):
        errors.append("result.quality_assessments must be an array")
        assessments = []
    for entry in assessments:
        if not isinstance(entry, dict):
            continue
        source_id = clean_text(entry.get("source_id"))
        audited = quality_by_id.get(source_id)
        if audited is None:
            errors.append(f"result.quality_assessments: unknown or non-included source {source_id!r}")
        elif entry.get("grade") != audited.get("computed_grade", audited.get("grade")):
            errors.append(f"result quality grade mismatch for {source_id}")
    audit_claims = {clean_text(item.get("claim_id")): item for item in review_audit.get("claims", []) if isinstance(item, dict)}
    claims = result.get("claims")
    if not isinstance(claims, list):
        errors.append("result.claims must be an array")
        claims = []
    if {clean_text(c.get("claim_id")) for c in claims if isinstance(c, dict)} != set(audit_claims):
        errors.append("result.claims ids differ from the validated synthesis (missing or invented claims)")
    for entry in claims:
        if not isinstance(entry, dict):
            continue
        ident = clean_text(entry.get("claim_id"))
        audited = audit_claims.get(ident)
        if audited is None:
            continue
        if entry.get("kind") != audited.get("kind"):
            errors.append(f"result claim {ident}: kind differs from audited claim")
        for phrase in scan_banned(entry.get("text")):
            errors.append(f"result claim {ident}: unsupported absolute claim {phrase!r}")
        entry_strings = scalar_strings(entry)
        quotes = [proof.get("quote", "") for proof in audited.get("evidence", []) if isinstance(proof, dict)]
        if not any(any(quote and quote in text for text in entry_strings) for quote in quotes):
            errors.append(f"result claim {ident}: no verbatim input quote back-linked in the entry")
    check_traceability(result, inventory, errors)
    finish(errors, warnings)


def main():
    parser = argparse.ArgumentParser(description="Protocol-frozen systematic review with auditable screening and synthesis")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_extract_parser(subparsers)
    screen = subparsers.add_parser("screen")
    screen.add_argument("--inventory", required=True)
    screen.add_argument("--protocol", required=True)
    screen.add_argument("--screening", required=True)
    screen.add_argument("--out", required=True)
    screen.set_defaults(func=command_screen)
    quality = subparsers.add_parser("quality")
    quality.add_argument("--inventory", required=True)
    quality.add_argument("--protocol", required=True)
    quality.add_argument("--screening", required=True)
    quality.add_argument("--quality", required=True)
    quality.add_argument("--out", required=True)
    quality.set_defaults(func=command_quality)
    synthesize = subparsers.add_parser("synthesize")
    synthesize.add_argument("--inventory", required=True)
    synthesize.add_argument("--screening", required=True)
    synthesize.add_argument("--quality", required=True)
    synthesize.add_argument("--synthesis", required=True)
    synthesize.add_argument("--out", required=True)
    synthesize.set_defaults(func=command_synthesize)
    check = subparsers.add_parser("check")
    check.add_argument("--inventory", required=True)
    check.add_argument("--screening", required=True)
    check.add_argument("--quality", required=True)
    check.add_argument("--review", required=True)
    check.add_argument("--result", required=True)
    check.set_defaults(func=command_check)
    main_error_wrapper(parser.parse_args())


if __name__ == "__main__":
    main()
