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
# Deep research: question decomposition, search planning, tool traces,
# evidence-bound synthesis with conflicts and bounded gaps.
# ---------------------------------------------------------------------------

CONCLUSION_KINDS = {"fact", "inference", "undetermined"}
SEARCH_STATUSES = {"executed", "provided_not_executed", "planned"}
CALL_STATUSES = {"ok", "failed"}
GAP_TYPES = {"search_gap", "evidence_gap"}
CONFLICT_STATUSES = {"resolved", "unresolved"}
SCOPE_STATEMENT = "结论仅针对本次有限输入快照与已记录检索；不声称全局召回、穷尽检索或全领域无遗漏。"


def detect_cycle(nodes, edges):
    state = {}

    def visit(node):
        state[node] = 1
        for child in edges.get(node, []):
            if state.get(child) == 1:
                return True
            if state.get(child, 0) == 0 and visit(child):
                return True
        state[node] = 2
        return False

    return any(state.get(node, 0) == 0 and visit(node) for node in nodes)


def validate_analysis(inventory, analysis):
    errors = []
    records = by_id(inventory)
    if not isinstance(analysis, dict):
        return ["analysis must be a JSON object"], {}
    sections = {}
    for name in ("subquestions", "search_plan", "tool_calls", "evidence", "conclusions", "conflicts", "gaps", "unused_sources", "uncovered_subquestions"):
        value = analysis.get(name)
        if not isinstance(value, list):
            errors.append(f"analysis.{name} must be an array (use [] when empty)")
            value = []
        sections[name] = value
    if errors:
        return errors, sections

    unique_ids(errors, sections["subquestions"], "id", "subquestions")
    unique_ids(errors, sections["search_plan"], "step_id", "search_plan")
    unique_ids(errors, sections["tool_calls"], "call_id", "tool_calls")
    unique_ids(errors, sections["evidence"], "evidence_id", "evidence")
    unique_ids(errors, sections["conclusions"], "conclusion_id", "conclusions")
    unique_ids(errors, sections["conflicts"], "conflict_id", "conflicts")
    unique_ids(errors, sections["gaps"], "gap_id", "gaps")

    subquestion_ids = {clean_text(item.get("id")) for item in sections["subquestions"] if isinstance(item, dict)}
    step_ids = {clean_text(item.get("step_id")) for item in sections["search_plan"] if isinstance(item, dict)}
    call_ids = {clean_text(item.get("call_id")) for item in sections["tool_calls"] if isinstance(item, dict)}
    evidence_ids = {clean_text(item.get("evidence_id")) for item in sections["evidence"] if isinstance(item, dict)}
    steps_by_id = {clean_text(item.get("step_id")): item for item in sections["search_plan"] if isinstance(item, dict)}
    calls_by_id = {clean_text(item.get("call_id")): item for item in sections["tool_calls"] if isinstance(item, dict)}
    evidence_by_id = {clean_text(item.get("evidence_id")): item for item in sections["evidence"] if isinstance(item, dict)}

    edges = {}
    for item in sections["subquestions"]:
        if not isinstance(item, dict):
            continue
        ident = clean_text(item.get("id"))
        require_text(errors, item.get("question"), f"subquestion {ident}.question")
        require_text(errors, item.get("aspect"), f"subquestion {ident}.aspect")
        require_text(errors, item.get("rationale"), f"subquestion {ident}.rationale")
        deps = item.get("depends_on")
        if not isinstance(deps, list):
            errors.append(f"subquestion {ident}.depends_on must be an array")
            deps = []
        for dep in deps:
            if dep not in subquestion_ids:
                errors.append(f"subquestion {ident}: unknown dependency {dep!r}")
            if dep == ident:
                errors.append(f"subquestion {ident}: self dependency")
        edges[ident] = [dep for dep in deps if dep in subquestion_ids]
    if detect_cycle(sorted(subquestion_ids), edges):
        errors.append("subquestion dependencies contain a cycle")

    for item in sections["tool_calls"]:
        if not isinstance(item, dict):
            continue
        ident = clean_text(item.get("call_id"))
        require_text(errors, item.get("tool"), f"tool_call {ident}.tool")
        if not isinstance(item.get("parameters"), dict) or not item.get("parameters"):
            errors.append(f"tool_call {ident}: parameters must be a non-empty object")
        if item.get("status") not in CALL_STATUSES:
            errors.append(f"tool_call {ident}: status must be ok or failed")
        if item.get("status") == "failed":
            require_text(errors, item.get("error"), f"tool_call {ident}.error")
        else:
            require_text(errors, item.get("result_summary"), f"tool_call {ident}.result_summary")
        returned = item.get("returned_source_ids")
        if not isinstance(returned, list):
            errors.append(f"tool_call {ident}.returned_source_ids must be an array")
            returned = []
        for source_id in returned:
            if source_id not in records:
                errors.append(f"tool_call {ident}: returned unknown source {source_id!r}")
        retry = item.get("retry_of")
        if retry is not None and retry not in call_ids:
            errors.append(f"tool_call {ident}: retry_of references unknown call {retry!r}")

    for item in sections["search_plan"]:
        if not isinstance(item, dict):
            continue
        ident = clean_text(item.get("step_id"))
        if item.get("subquestion_id") not in subquestion_ids:
            errors.append(f"search step {ident}: unknown subquestion_id")
        require_text(errors, item.get("query"), f"search step {ident}.query")
        require_text(errors, item.get("stop_condition"), f"search step {ident}.stop_condition")
        scope = item.get("sources_scope")
        if not isinstance(scope, list) or not scope or not all(isinstance(entry, str) and entry.strip() for entry in scope):
            errors.append(f"search step {ident}.sources_scope must be a non-empty string array")
        order = item.get("order")
        if not isinstance(order, int) or isinstance(order, bool) or order < 1:
            errors.append(f"search step {ident}.order must be an integer >= 1")
        status = item.get("status")
        if status not in SEARCH_STATUSES:
            errors.append(f"search step {ident}: invalid status")
        linked_calls = item.get("tool_call_ids")
        returned = item.get("returned_source_ids")
        if not isinstance(linked_calls, list) or not isinstance(returned, list):
            errors.append(f"search step {ident}: tool_call_ids and returned_source_ids must be arrays")
            continue
        for call_id in linked_calls:
            if call_id not in call_ids:
                errors.append(f"search step {ident}: unknown tool_call_id {call_id!r}")
        for source_id in returned:
            if source_id not in records:
                errors.append(f"search step {ident}: returned unknown source {source_id!r}")
        if status == "executed":
            if not linked_calls:
                errors.append(f"search step {ident}: executed step must reference at least one recorded tool call")
            elif not any(calls_by_id.get(call_id, {}).get("status") == "ok" for call_id in linked_calls):
                errors.append(f"search step {ident}: executed step needs at least one successful tool call")
        elif linked_calls or returned:
            errors.append(f"search step {ident}: not-executed step must not claim tool calls or returned sources")

    used_sources = set()
    for item in sections["evidence"]:
        if not isinstance(item, dict):
            continue
        ident = clean_text(item.get("evidence_id"))
        source_id = clean_text(item.get("source_id"))
        if source_id not in records:
            errors.append(f"evidence {ident}: unknown source_id {source_id!r} (fabricated sources are rejected)")
            continue
        used_sources.add(source_id)
        problem = quote_error(records[source_id], item, f"evidence {ident}")
        if problem:
            errors.append(problem)
        linked = item.get("subquestion_ids")
        if not isinstance(linked, list) or not linked:
            errors.append(f"evidence {ident}: at least one subquestion_id required")
        else:
            for subquestion_id in linked:
                if subquestion_id not in subquestion_ids:
                    errors.append(f"evidence {ident}: unknown subquestion_id {subquestion_id!r}")

    def resolve_refs(refs, label):
        resolved = []
        if not isinstance(refs, list):
            errors.append(f"{label}: evidence_refs must be an array")
            return resolved
        for ref in refs:
            if ref not in evidence_ids:
                errors.append(f"{label}: unknown evidence_ref {ref!r}")
            else:
                resolved.append(evidence_by_id[ref])
        return resolved

    covered_subquestions = set()
    for item in sections["conclusions"]:
        if not isinstance(item, dict):
            continue
        ident = clean_text(item.get("conclusion_id"))
        require_text(errors, item.get("text"), f"conclusion {ident}.text")
        for phrase in scan_banned(item.get("text")):
            errors.append(f"conclusion {ident}: unsupported absolute claim {phrase!r} on a finite snapshot")
        if item.get("kind") not in CONCLUSION_KINDS:
            errors.append(f"conclusion {ident}: kind must be fact/inference/undetermined")
        linked = item.get("subquestion_ids")
        if not isinstance(linked, list) or not linked:
            errors.append(f"conclusion {ident}: at least one subquestion_id required")
        else:
            for subquestion_id in linked:
                if subquestion_id not in subquestion_ids:
                    errors.append(f"conclusion {ident}: unknown subquestion_id {subquestion_id!r}")
                covered_subquestions.add(subquestion_id)
        refs = item.get("evidence_refs")
        if not isinstance(refs, list) or not refs:
            errors.append(f"conclusion {ident}: every conclusion needs at least one evidence_ref back to input")
        resolve_refs(refs, f"conclusion {ident}")
        confidence = item.get("confidence")
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) or not 0 <= confidence <= 1:
            errors.append(f"conclusion {ident}: confidence must be a number in 0..1")
        if item.get("kind") in {"inference", "undetermined"}:
            require_text(errors, item.get("uncertainty"), f"conclusion {ident}.uncertainty")
        elif not isinstance(item.get("uncertainty"), str):
            errors.append(f"conclusion {ident}.uncertainty must be a string")

    for item in sections["conflicts"]:
        if not isinstance(item, dict):
            continue
        ident = clean_text(item.get("conflict_id"))
        require_text(errors, item.get("topic"), f"conflict {ident}.topic")
        if item.get("status") not in CONFLICT_STATUSES:
            errors.append(f"conflict {ident}: status must be resolved/unresolved")
        require_text(errors, item.get("resolution"), f"conflict {ident}.resolution")
        resolved = resolve_refs(item.get("evidence_refs"), f"conflict {ident}")
        if len(resolved) < 2 or len({clean_text(entry.get("source_id")) for entry in resolved}) < 2:
            errors.append(f"conflict {ident}: needs evidence_refs from at least two distinct sources")

    for item in sections["gaps"]:
        if not isinstance(item, dict):
            continue
        ident = clean_text(item.get("gap_id"))
        require_text(errors, item.get("text"), f"gap {ident}.text")
        require_text(errors, item.get("scope_note"), f"gap {ident}.scope_note")
        for phrase in scan_banned(item.get("text")):
            errors.append(f"gap {ident}: unsupported absolute claim {phrase!r}; a search miss is not proof of absence")
        gap_type = item.get("type")
        if gap_type not in GAP_TYPES:
            errors.append(f"gap {ident}: type must be search_gap/evidence_gap")
        if gap_type == "search_gap":
            steps = item.get("search_step_ids")
            if not isinstance(steps, list) or not steps:
                errors.append(f"gap {ident}: search_gap must cite executed search steps with empty returns")
            else:
                valid = False
                for step_id in steps:
                    step = steps_by_id.get(step_id)
                    if step is None:
                        errors.append(f"gap {ident}: unknown search_step_id {step_id!r}")
                    elif step.get("status") == "executed" and step.get("returned_source_ids") == []:
                        valid = True
                if not valid:
                    errors.append(f"gap {ident}: no cited step is an executed search with zero returned sources")
        elif gap_type == "evidence_gap":
            resolved = resolve_refs(item.get("evidence_refs"), f"gap {ident}")
            if not resolved:
                errors.append(f"gap {ident}: evidence_gap must cite evidence showing the open problem")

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
    unaccounted = sorted(set(records) - used_sources - unused_seen)
    if unaccounted:
        errors.append("sources neither used as evidence nor explained in unused_sources: " + ", ".join(unaccounted))

    uncovered_seen = set()
    for item in sections["uncovered_subquestions"]:
        if not isinstance(item, dict):
            continue
        ident = clean_text(item.get("id"))
        if ident not in subquestion_ids:
            errors.append(f"uncovered_subquestions: unknown id {ident!r}")
        if ident in uncovered_seen:
            errors.append(f"uncovered_subquestions: duplicate id {ident!r}")
        uncovered_seen.add(ident)
        require_text(errors, item.get("reason"), f"uncovered subquestion {ident}.reason")
    missing_coverage = sorted(subquestion_ids - covered_subquestions - uncovered_seen)
    if missing_coverage:
        errors.append("subquestions without a conclusion or an explicit uncovered reason: " + ", ".join(missing_coverage))

    if inventory["source_count"] > 0:
        for name in ("subquestions", "search_plan", "evidence", "conclusions"):
            if not sections[name]:
                errors.append(f"non-empty input requires at least one entry in {name}")
    else:
        for name in ("evidence", "conclusions", "conflicts", "unused_sources"):
            if sections[name]:
                errors.append(f"empty input cannot have {name}; do not fabricate sources or findings")
    return errors, sections


def command_assemble(args):
    inventory = read_json(args.inventory)
    gate_verified(inventory)
    analysis = read_json(args.analysis)
    errors, sections = validate_analysis(inventory, analysis)
    if errors:
        emit({"status": "invalid", "error_count": len(errors), "errors": errors[:60]}, 1)
    executed = [item for item in sections["search_plan"] if item.get("status") == "executed"]
    audit = {
        "case_id": inventory["case_id"],
        "status": "complete",
        "scope_statement": SCOPE_STATEMENT,
        "summary": {
            "source_count": inventory["source_count"],
            "subquestion_count": len(sections["subquestions"]),
            "search_step_count": len(sections["search_plan"]),
            "executed_search_count": len(executed),
            "tool_call_count": len(sections["tool_calls"]),
            "evidence_count": len(sections["evidence"]),
            "conclusion_count": len(sections["conclusions"]),
            "conflict_count": len(sections["conflicts"]),
            "gap_count": len(sections["gaps"]),
            "unused_source_count": len(sections["unused_sources"]),
            "uncovered_subquestion_count": len(sections["uncovered_subquestions"]),
        },
        "coverage": {
            "problem_decomposition": bool(sections["subquestions"]) or inventory["source_count"] == 0,
            "search_coverage": bool(sections["search_plan"]) or inventory["source_count"] == 0,
            "evidence_backlink": bool(sections["evidence"]) or inventory["source_count"] == 0,
            "conflict_review": True,
            "synthesis": bool(sections["conclusions"]) or inventory["source_count"] == 0,
            "research_gaps": True,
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
    for name in ("subquestions", "search_plan", "evidence", "conclusions", "conflicts", "gaps"):
        if name not in result:
            errors.append(f"result missing required section: {name}")
    if errors:
        finish(errors, warnings)

    def ids_of(entries, key):
        return {clean_text(entry.get(key)) for entry in entries if isinstance(entry, dict)}

    for name, key in (("subquestions", "id"), ("search_plan", "step_id"), ("evidence", "evidence_id"),
                      ("conclusions", "conclusion_id"), ("conflicts", "conflict_id"), ("gaps", "gap_id")):
        audit_entries = audit.get(name, [])
        result_entries = result.get(name, [])
        if not isinstance(result_entries, list):
            errors.append(f"result.{name} must be an array")
            continue
        if ids_of(result_entries, key) != ids_of(audit_entries, key):
            errors.append(f"result.{name} ids differ from the validated audit (missing or invented entries)")

    audit_evidence = {clean_text(item.get("evidence_id")): item for item in audit.get("evidence", [])}
    for entry in result.get("evidence", []):
        if not isinstance(entry, dict):
            continue
        source_id = clean_text(entry.get("source_id"))
        if source_id in records:
            problem = quote_error(records[source_id], entry, f"result evidence {entry.get('evidence_id')}")
            if problem:
                errors.append(problem)
    for entry in result.get("conclusions", []):
        if not isinstance(entry, dict):
            continue
        ident = clean_text(entry.get("conclusion_id"))
        audited = next((item for item in audit.get("conclusions", []) if item.get("conclusion_id") == ident), None)
        if audited is None:
            continue
        if entry.get("kind") != audited.get("kind"):
            errors.append(f"result conclusion {ident}: kind differs from audited conclusion")
        for phrase in scan_banned(entry.get("text")):
            errors.append(f"result conclusion {ident}: unsupported absolute claim {phrase!r}")
        entry_strings = scalar_strings(entry)
        quotes = [audit_evidence[ref]["quote"] for ref in audited.get("evidence_refs", []) if ref in audit_evidence]
        if not any(any(quote in text for text in entry_strings) for quote in quotes):
            errors.append(f"result conclusion {ident}: no verbatim input quote back-linked in the entry")
    for entry in result.get("gaps", []):
        if isinstance(entry, dict):
            for phrase in scan_banned(entry.get("text")):
                errors.append(f"result gap {entry.get('gap_id')}: unsupported absolute claim {phrase!r}")
    executed_audit = {clean_text(item.get("step_id")): item.get("status") for item in audit.get("search_plan", [])}
    for entry in result.get("search_plan", []):
        if isinstance(entry, dict) and clean_text(entry.get("step_id")) in executed_audit:
            if entry.get("status") != executed_audit[clean_text(entry.get("step_id"))]:
                errors.append(f"result search step {entry.get('step_id')}: execution status differs from audit")
    check_traceability(result, inventory, errors)
    finish(errors, warnings)


def main():
    parser = argparse.ArgumentParser(description="Deep research decomposition, search trace and evidence-bound synthesis")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_extract_parser(subparsers)
    assemble = subparsers.add_parser("assemble")
    assemble.add_argument("--inventory", required=True)
    assemble.add_argument("--analysis", required=True)
    assemble.add_argument("--out", required=True)
    assemble.set_defaults(func=command_assemble)
    check = subparsers.add_parser("check")
    check.add_argument("--inventory", required=True)
    check.add_argument("--audit", required=True)
    check.add_argument("--result", required=True)
    check.set_defaults(func=command_check)
    main_error_wrapper(parser.parse_args())


if __name__ == "__main__":
    main()
