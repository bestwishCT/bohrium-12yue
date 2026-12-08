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
# Frontier & trend analysis: recomputable yearly/window statistics, topic
# evolution, phase representatives and bounded gap claims on a finite snapshot.
# ---------------------------------------------------------------------------

CLAIM_KINDS = {"trend", "evolution", "representative", "gap", "synthesis"}
GAP_TYPES = {"unresolved_problem", "method_failure", "evidence_conflict"}
CRITERIA = {"method_first", "milestone", "snapshot_most_cited", "other"}
SCOPE_STATEMENT = "统计与结论仅基于本次有限输入快照的年度分布；不代表全领域产出，不声称全局召回。"


def compute_stats(inventory, assignments, window):
    records = inventory["records"]
    topics_by_source = {}
    for item in assignments:
        topics_by_source[item["source_id"]] = item.get("topic_ids", [])
    yearly = defaultdict(int)
    undated = []
    basis_counts = defaultdict(int)
    topic_yearly = defaultdict(lambda: defaultdict(int))
    for record in records:
        year = record.get("year")
        if year is None:
            undated.append(record["source_id"])
            continue
        yearly[str(year)] += 1
        basis = record.get("year_basis") or "unspecified"
        basis_counts[basis] += 1
        for topic_id in topics_by_source.get(record["source_id"], []):
            topic_yearly[topic_id][str(year)] += 1
    years = sorted(int(year) for year in yearly)
    windows = []
    if years:
        start = years[0]
        end = years[-1]
        index = 0
        while start <= end:
            index += 1
            stop = min(start + window - 1, end)
            window_years = [str(year) for year in range(start, stop + 1)]
            count = sum(yearly.get(year, 0) for year in window_years)
            topic_counts = {}
            for topic_id, counts in sorted(topic_yearly.items()):
                total = sum(counts.get(year, 0) for year in window_years)
                if total:
                    topic_counts[topic_id] = total
            windows.append({"window_id": f"W{index}", "start": start, "end": stop, "count": count, "topic_counts": topic_counts})
            start = stop + 1
    growth = []
    for previous, current in zip(windows, windows[1:]):
        delta = current["count"] - previous["count"]
        rate = round(delta / previous["count"], 3) if previous["count"] else None
        growth.append({"from": previous["window_id"], "to": current["window_id"], "delta": delta, "rate": rate})
    return {
        "source_count": len(records),
        "dated_count": len(records) - len(undated),
        "undated_source_ids": sorted(undated),
        "yearly": dict(sorted(yearly.items())),
        "year_basis_counts": dict(sorted(basis_counts.items())),
        "windows": windows,
        "growth": growth,
        "topic_yearly": {topic_id: dict(sorted(counts.items())) for topic_id, counts in sorted(topic_yearly.items())},
        "window_size": window,
    }


def stats_lookup(stats):
    lookup = {}
    for year, count in stats["yearly"].items():
        lookup[f"yearly.{year}"] = count
    for item in stats["windows"]:
        lookup[f"windows.{item['window_id']}.count"] = item["count"]
        lookup[f"windows.{item['window_id']}.start"] = item["start"]
        lookup[f"windows.{item['window_id']}.end"] = item["end"]
        for topic_id, count in item["topic_counts"].items():
            lookup[f"windows.{item['window_id']}.topics.{topic_id}"] = count
    for item in stats["growth"]:
        key = f"growth.{item['from']}->{item['to']}"
        lookup[f"{key}.delta"] = item["delta"]
        lookup[f"{key}.rate"] = item["rate"]
    for topic_id, counts in stats["topic_yearly"].items():
        for year, count in counts.items():
            lookup[f"topic_yearly.{topic_id}.{year}"] = count
    lookup["dated_count"] = stats["dated_count"]
    lookup["source_count"] = stats["source_count"]
    return lookup


def validate_analysis(inventory, analysis, window):
    errors = []
    records = by_id(inventory)
    if not isinstance(analysis, dict):
        return ["analysis must be a JSON object"], {}, {}
    sections = {}
    for name in ("topics", "assignments", "phases", "representatives", "phases_without_representative", "claims"):
        value = analysis.get(name)
        if not isinstance(value, list):
            errors.append(f"analysis.{name} must be an array (use [] when empty)")
            value = []
        sections[name] = value
    if errors:
        return errors, sections, {}

    unique_ids(errors, sections["topics"], "topic_id", "topics")
    unique_ids(errors, sections["assignments"], "source_id", "assignments")
    unique_ids(errors, sections["phases"], "phase_id", "phases")
    unique_ids(errors, sections["claims"], "claim_id", "claims")
    topic_ids = {clean_text(item.get("topic_id")) for item in sections["topics"] if isinstance(item, dict)}
    phase_ids = {clean_text(item.get("phase_id")) for item in sections["phases"] if isinstance(item, dict)}
    phases_by_id = {clean_text(item.get("phase_id")): item for item in sections["phases"] if isinstance(item, dict)}

    for item in sections["topics"]:
        if not isinstance(item, dict):
            continue
        ident = clean_text(item.get("topic_id"))
        require_text(errors, item.get("canonical_term"), f"topic {ident}.canonical_term")
        require_text(errors, item.get("definition"), f"topic {ident}.definition")
        aliases = item.get("aliases")
        if not isinstance(aliases, list) or not all(isinstance(alias, str) for alias in aliases):
            errors.append(f"topic {ident}.aliases must be a string array (use [] when none)")

    assigned = set()
    for item in sections["assignments"]:
        if not isinstance(item, dict):
            continue
        source_id = clean_text(item.get("source_id"))
        if source_id not in records:
            errors.append(f"assignment: unknown source_id {source_id!r} (fabricated sources rejected)")
            continue
        assigned.add(source_id)
        linked = item.get("topic_ids")
        if not isinstance(linked, list):
            errors.append(f"assignment {source_id}.topic_ids must be an array")
            linked = []
        for topic_id in linked:
            if topic_id not in topic_ids:
                errors.append(f"assignment {source_id}: unknown topic_id {topic_id!r}")
        if linked:
            problem = quote_error(records[source_id], item, f"assignment {source_id}")
            if problem:
                errors.append(problem)
        elif not clean_text(item.get("reason")):
            errors.append(f"assignment {source_id}: unassigned source needs a reason")
    missing = sorted(set(records) - assigned)
    if missing:
        errors.append("sources without topic assignment: " + ", ".join(missing))

    stats = compute_stats(inventory, [item for item in sections["assignments"] if isinstance(item, dict)], window)
    lookup = stats_lookup(stats)
    years = sorted(int(year) for year in stats["yearly"])

    ordered_phases = []
    for item in sections["phases"]:
        if not isinstance(item, dict):
            continue
        ident = clean_text(item.get("phase_id"))
        require_text(errors, item.get("name"), f"phase {ident}.name")
        require_text(errors, item.get("basis"), f"phase {ident}.basis (why the phase boundary is drawn here)")
        start, end = item.get("start_year"), item.get("end_year")
        if not isinstance(start, int) or isinstance(start, bool) or not isinstance(end, int) or isinstance(end, bool) or start > end:
            errors.append(f"phase {ident}: start_year/end_year must be integers with start <= end")
            continue
        ordered_phases.append((start, end, ident))
        evidence = item.get("evidence")
        if not require_list(errors, evidence, f"phase {ident}.evidence", 1):
            evidence = []
        for proof in evidence:
            if not isinstance(proof, dict):
                continue
            source_id = clean_text(proof.get("source_id"))
            if source_id not in records:
                errors.append(f"phase {ident}: unknown evidence source {source_id!r}")
                continue
            problem = quote_error(records[source_id], proof, f"phase {ident}")
            if problem:
                errors.append(problem)
    ordered_phases.sort()
    if years:
        if not ordered_phases:
            errors.append("dated sources exist but no phases are declared")
        else:
            if ordered_phases[0][0] != years[0] or ordered_phases[-1][1] != years[-1]:
                errors.append("phases must span exactly the observed year range")
            for previous, current in zip(ordered_phases, ordered_phases[1:]):
                if current[0] <= previous[1]:
                    errors.append(f"phases {previous[2]} and {current[2]} overlap")
                elif current[0] != previous[1] + 1:
                    errors.append(f"phases {previous[2]} and {current[2]} leave a year gap")
    elif ordered_phases:
        errors.append("no dated sources exist; phases must be empty")

    represented = set()
    citation_only = True
    for item in sections["representatives"]:
        if not isinstance(item, dict):
            continue
        source_id = clean_text(item.get("source_id"))
        phase_id = clean_text(item.get("phase_id"))
        label = f"representative {source_id}@{phase_id}"
        if source_id not in records:
            errors.append(f"{label}: unknown source_id")
            continue
        phase = phases_by_id.get(phase_id)
        if phase is None:
            errors.append(f"{label}: unknown phase_id")
            continue
        year = records[source_id].get("year")
        if year is None:
            errors.append(f"{label}: undated source cannot represent a dated phase")
        elif not phase.get("start_year") <= year <= phase.get("end_year"):
            errors.append(f"{label}: source year {year} outside the phase range")
        criterion = item.get("criterion")
        if criterion not in CRITERIA:
            errors.append(f"{label}: criterion must be one of {sorted(CRITERIA)}")
        if criterion != "snapshot_most_cited":
            citation_only = False
        require_text(errors, item.get("rationale"), f"{label}.rationale (selection rule, not just citation rank)")
        problem = quote_error(records[source_id], item, label)
        if problem:
            errors.append(problem)
        represented.add(phase_id)
    skip_seen = set()
    for item in sections["phases_without_representative"]:
        if not isinstance(item, dict):
            continue
        phase_id = clean_text(item.get("phase_id"))
        if phase_id not in phase_ids:
            errors.append(f"phases_without_representative: unknown phase {phase_id!r}")
        if phase_id in skip_seen:
            errors.append(f"phases_without_representative: duplicate phase {phase_id!r}")
        skip_seen.add(phase_id)
        require_text(errors, item.get("reason"), f"phase {phase_id} no-representative reason")
    uncovered_phases = sorted(phase_ids - represented - skip_seen)
    if uncovered_phases:
        errors.append("phases without a representative or an explicit reason: " + ", ".join(uncovered_phases))
    if sections["representatives"] and citation_only:
        errors.append("representative selection must not rely solely on snapshot citation counts")

    for item in sections["claims"]:
        if not isinstance(item, dict):
            continue
        ident = clean_text(item.get("claim_id"))
        require_text(errors, item.get("text"), f"claim {ident}.text")
        for phrase in scan_banned(item.get("text")):
            errors.append(f"claim {ident}: unsupported absolute claim {phrase!r} on a finite snapshot")
        kind = item.get("kind")
        if kind not in CLAIM_KINDS:
            errors.append(f"claim {ident}: kind must be one of {sorted(CLAIM_KINDS)}")
        if not isinstance(item.get("uncertainty"), str):
            errors.append(f"claim {ident}.uncertainty must be a string")
        evidence = item.get("evidence")
        if not require_list(errors, evidence, f"claim {ident}.evidence", 1):
            evidence = []
        sources = set()
        for proof in evidence:
            if not isinstance(proof, dict):
                continue
            source_id = clean_text(proof.get("source_id"))
            if source_id not in records:
                errors.append(f"claim {ident}: unknown evidence source {source_id!r} (fabricated references rejected)")
                continue
            sources.add(source_id)
            problem = quote_error(records[source_id], proof, f"claim {ident}")
            if problem:
                errors.append(problem)
        if kind == "trend":
            refs = item.get("stat_refs")
            if not require_list(errors, refs, f"claim {ident}.stat_refs", 1):
                refs = []
            for ref in refs:
                if not isinstance(ref, dict):
                    errors.append(f"claim {ident}: stat_ref must be an object with path and value")
                    continue
                path = ref.get("path")
                if path not in lookup:
                    errors.append(f"claim {ident}: stat path {path!r} does not exist in the recomputed statistics")
                elif ref.get("value") != lookup[path]:
                    errors.append(f"claim {ident}: stat value for {path!r} is {lookup[path]!r}, not {ref.get('value')!r}")
                elif ref.get("value") is not None and str(ref.get("value")) not in clean_text(item.get("text")):
                    errors.append(f"claim {ident}: cited stat value {ref.get('value')!r} does not appear in the claim text")
            for number in re.findall(r"\d+(?:\.\d+)?", clean_text(item.get("text"))):
                observed_years = {str(year) for year in range(years[0], years[-1] + 1)} if years else set()
                allowed = {str(ref.get("value")) for ref in refs if isinstance(ref, dict)} | observed_years | {str(window)}
                if number not in allowed:
                    errors.append(f"claim {ident}: number {number!r} in text is not backed by a cited stat, an observed year or the window size")
        elif kind == "evolution":
            for key in ("from_term", "to_term", "why"):
                require_text(errors, item.get(key), f"claim {ident}.{key}")
            if len(sources) < 2:
                errors.append(f"claim {ident}: evolution needs evidence from at least two distinct sources")
            else:
                evidence_years = {records[source_id].get("year") for source_id in sources if source_id in records}
                if len({year for year in evidence_years if year is not None}) < 2:
                    errors.append(f"claim {ident}: evolution evidence must span at least two distinct years")
        elif kind == "gap":
            if item.get("gap_type") not in GAP_TYPES:
                errors.append(f"claim {ident}: gap_type must be one of {sorted(GAP_TYPES)}")
            require_text(errors, item.get("exclusion_basis"), f"claim {ident}.exclusion_basis (what was checked and excluded, not just a search miss)")
        elif kind == "representative":
            if clean_text(item.get("source_id")) not in {clean_text(rep.get("source_id")) for rep in sections["representatives"] if isinstance(rep, dict)}:
                errors.append(f"claim {ident}: representative claim must reference a declared representative work")

    if inventory["source_count"] == 0:
        for name in ("topics", "assignments", "phases", "representatives", "claims"):
            if sections[name]:
                errors.append(f"empty input cannot have {name}; do not fabricate sources or trends")
    return errors, sections, stats


def command_analyze(args):
    inventory = read_json(args.inventory)
    gate_verified(inventory)
    if args.window < 1:
        emit({"status": "invalid", "errors": ["--window must be an integer >= 1"]}, 1)
    analysis = read_json(args.analysis)
    errors, sections, stats = validate_analysis(inventory, analysis, args.window)
    if errors:
        emit({"status": "invalid", "error_count": len(errors), "errors": errors[:60]}, 1)
    audit = {
        "case_id": inventory["case_id"],
        "status": "complete",
        "scope_statement": SCOPE_STATEMENT,
        "stats": stats,
        "summary": {
            "source_count": stats["source_count"],
            "dated_count": stats["dated_count"],
            "undated_count": len(stats["undated_source_ids"]),
            "topic_count": len(sections["topics"]),
            "phase_count": len(sections["phases"]),
            "representative_count": len(sections["representatives"]),
            "claim_count": len(sections["claims"]),
            "trend_claim_count": sum(claim.get("kind") == "trend" for claim in sections["claims"]),
            "gap_claim_count": sum(claim.get("kind") == "gap" for claim in sections["claims"]),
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
    for name in ("topics", "assignments", "phases", "representatives", "claims", "stats"):
        if name not in result:
            errors.append(f"result missing required section: {name}")
    if errors:
        finish(errors, warnings)
    if result.get("stats") != audit.get("stats"):
        errors.append("result.stats differ from the recomputed statistics; trend numbers must be reproducible")
    lookup = stats_lookup(audit["stats"])

    def ids_of(entries, key):
        return {clean_text(entry.get(key)) for entry in entries if isinstance(entry, dict)}

    for name, key in (("topics", "topic_id"), ("assignments", "source_id"), ("phases", "phase_id"), ("claims", "claim_id")):
        entries = result.get(name)
        if not isinstance(entries, list):
            errors.append(f"result.{name} must be an array")
            continue
        if ids_of(entries, key) != ids_of(audit.get(name, []), key):
            errors.append(f"result.{name} ids differ from the validated audit (missing or invented entries)")
    audit_claims = {clean_text(item.get("claim_id")): item for item in audit.get("claims", []) if isinstance(item, dict)}
    for entry in result.get("claims", []):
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
        if audited.get("kind") == "trend":
            for ref in audited.get("stat_refs", []):
                path = ref.get("path")
                if path in lookup and ref.get("value") != lookup[path]:
                    errors.append(f"result claim {ident}: audited stat {path!r} no longer matches recomputed statistics")
    check_traceability(result, inventory, errors)
    finish(errors, warnings)


def main():
    parser = argparse.ArgumentParser(description="Snapshot trend statistics, topic evolution and bounded frontier claims")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_extract_parser(subparsers)
    analyze = subparsers.add_parser("analyze")
    analyze.add_argument("--inventory", required=True)
    analyze.add_argument("--analysis", required=True)
    analyze.add_argument("--out", required=True)
    analyze.add_argument("--window", type=int, default=3)
    analyze.set_defaults(func=command_analyze)
    check = subparsers.add_parser("check")
    check.add_argument("--inventory", required=True)
    check.add_argument("--audit", required=True)
    check.add_argument("--result", required=True)
    check.set_defaults(func=command_check)
    main_error_wrapper(parser.parse_args())


if __name__ == "__main__":
    main()
