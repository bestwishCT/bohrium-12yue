#!/usr/bin/env python3
import argparse
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

TITLE_KEYS = ("title", "paper_title", "name", "题名", "标题")
ABSTRACT_KEYS = ("abstract", "summary", "摘要")
ID_KEYS = ("record_id", "candidate_id", "paper_id", "id", "uid", "key")
DECISIONS = {"keep", "pending", "exclude"}
RELATIONS = {"direct", "indirect", "unrelated"}
ROLES = {"core_evidence", "method_reference", "background", "none"}
DUPLICATE_ACTIONS = {"unique", "canonical", "variant", "same_study_distinct_report"}
CONFLICT_STATUSES = {"none", "resolved", "unresolved"}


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
    if isinstance(value, (int, float)):
        return str(value)
    return ""


def normalized_title(value):
    value = unicodedata.normalize("NFKC", clean_text(value)).casefold()
    return "".join(char for char in value if char.isalnum())


def normalized_doi(value):
    value = clean_text(value).strip().casefold()
    value = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", value)
    value = re.sub(r"^doi:\s*", "", value)
    return value.rstrip(" .;,)\]")


def first_value(record, keys):
    for key in keys:
        if key in record and clean_text(record[key]):
            return clean_text(record[key])
    return ""


def iter_nodes(value, path="$"):
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from iter_nodes(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from iter_nodes(child, f"{path}[{index}]")


def candidate_score(path, records):
    if not records or not all(isinstance(item, dict) for item in records):
        return -1
    attributed = sum(bool(first_value(item, TITLE_KEYS + ABSTRACT_KEYS)) for item in records)
    if not attributed:
        return -1
    hints = ("candidate", "paper", "record", "literature", "search_result", "input")
    hint_score = 20 if any(hint in path.casefold() for hint in hints) else 0
    return attributed * 10 + len(records) + hint_score


def locate_candidates(case):
    choices = []
    for path, value in iter_nodes(case):
        if isinstance(value, list):
            score = candidate_score(path, value)
            if score >= 0:
                choices.append((score, len(path), path, value))
    if not choices:
        leaf_names = {"candidates", "papers", "records", "search_results"}
        empty_choices = [(len(path), path, value) for path, value in iter_nodes(case) if isinstance(value, list) and not value and path.rsplit(".", 1)[-1] in leaf_names]
        if empty_choices:
            _, path, records = min(empty_choices)
            return path, records
        raise ValueError("Cannot locate candidates; rerun with --candidate-path JSON path")
    _, _, path, records = max(choices, key=lambda item: (item[0], -item[1]))
    return path, records


def resolve_candidate_path(case, path):
    if not isinstance(path, str) or not path.startswith("$"):
        raise ValueError("--candidate-path must be a JSON path starting with $")
    current = case
    for match in re.finditer(r"\.([^.[\]]+)|\[(\d+)\]", path):
        key, index = match.groups()
        if key is not None:
            if not isinstance(current, dict) or key not in current:
                raise ValueError(f"Candidate path does not exist: {path}")
            current = current[key]
        else:
            if not isinstance(current, list) or int(index) >= len(current):
                raise ValueError(f"Candidate path does not exist: {path}")
            current = current[int(index)]
    if not isinstance(current, list) or not all(isinstance(item, dict) for item in current):
        raise ValueError("--candidate-path must identify an array of objects")
    return path, current


def unique_record_id(record, source_path, index, used):
    base = first_value(record, ID_KEYS) or f"record-{index + 1:03d}"
    record_id = base
    suffix = 2
    while record_id in used:
        record_id = f"{base}#{suffix}"
        suffix += 1
    used.add(record_id)
    return record_id


def duplicate_groups(items):
    parents = {item["record_id"]: item["record_id"] for item in items}

    def find(item_id):
        while parents[item_id] != item_id:
            parents[item_id] = parents[parents[item_id]]
            item_id = parents[item_id]
        return item_id

    def union(left, right):
        left, right = find(left), find(right)
        if left != right:
            parents[right] = left

    dois = defaultdict(list)
    titles = defaultdict(list)
    for item in items:
        if item["doi"]:
            dois[normalized_doi(item["doi"])].append(item["record_id"])
        title = normalized_title(item["title"])
        if len(title) >= 12:
            titles[title].append(item["record_id"])
    for values in list(dois.values()) + list(titles.values()):
        for item_id in values[1:]:
            union(values[0], item_id)
    groups = defaultdict(list)
    for item in items:
        groups[find(item["record_id"])].append(item["record_id"])
    result = {}
    for index, values in enumerate(sorted((v for v in groups.values() if len(v) > 1), key=lambda v: v[0]), 1):
        for item_id in values:
            result[item_id] = f"D{index:03d}"
    return result


def command_extract(args):
    case = read_json(args.case)
    source_path, records = resolve_candidate_path(case, args.candidate_path) if args.candidate_path else locate_candidates(case)
    used = set()
    inventory = []
    for index, record in enumerate(records):
        record_id = unique_record_id(record, source_path, index, used)
        inventory.append({
            "record_id": record_id,
            "input_id": first_value(record, ID_KEYS) or record_id,
            "input_index": index + 1,
            "source_path": f"{source_path}[{index}]",
            "title": first_value(record, TITLE_KEYS),
            "abstract": first_value(record, ABSTRACT_KEYS),
            "doi": first_value(record, ("doi", "DOI")),
            "year": first_value(record, ("year", "publication_year", "published_year", "年份")),
            "venue": first_value(record, ("venue", "journal", "publication", "container-title")),
            "url": first_value(record, ("url", "link", "landing_page")),
            "publication_type": first_value(record, ("publication_type", "type", "genre")),
            "metadata_missing": [field for field in ("title", "abstract", "year") if not (first_value(record, TITLE_KEYS) if field == "title" else first_value(record, ABSTRACT_KEYS) if field == "abstract" else first_value(record, ("year", "publication_year", "published_year", "年份")))],
            "original": record,
        })
    groups = duplicate_groups(inventory)
    for item in inventory:
        item["duplicate_group_id"] = groups.get(item["record_id"], "")
    case_id = clean_text(case.get("case_id")) if isinstance(case, dict) else ""
    if not case_id and isinstance(case, dict):
        case_id = clean_text(case.get("id"))
    output_contract = case.get("output_contract") if isinstance(case, dict) else None
    payload = {
        "case_id": case_id,
        "candidate_source_path": source_path,
        "candidate_path_is_explicit": bool(args.candidate_path),
        "candidate_selection_verified": False,
        "candidate_count": len(inventory),
        "output_contract": output_contract,
        "records": inventory,
    }
    decisions = []
    for item in inventory:
        decisions.append({
            "record_id": item["record_id"],
            "input_id": item["input_id"],
            "input_index": item["input_index"],
            "title": item["title"],
            "relation": "indirect",
            "decision": "pending",
            "evidence_role": "none",
            "exclusion_reason": "",
            "scores": {"question": 0, "object": 0, "method": 0, "evidence": 0, "scope": 0},
            "evidence": [{"source_path": item["source_path"], "field": "title", "quote": item["title"], "supports": "title-only placeholder; replace with actual decision evidence"}],
            "confidence": 0.0,
            "uncertainty": ["Replace this template with a literal, evidence-based decision."],
            "duplicate_group_id": item["duplicate_group_id"],
            "duplicate_action": "unreviewed" if item["duplicate_group_id"] else "unique",
            "canonical_record_id": item["record_id"],
            "conflict": {"status": "none", "notes": "", "opinion_record_ids": []},
            "rationale": "",
        })
    write_json(args.out + "/inventory.json", payload)
    write_json(args.out + "/decisions.template.json", decisions)
    print(json.dumps({"status": "extracted", "requires_candidate_source_verification": True, "case_id": case_id, "candidate_source_path": source_path, "candidate_count": len(inventory), "duplicate_candidate_groups": len(set(groups.values())), "inventory": args.out + "/inventory.json", "decision_template": args.out + "/decisions.template.json"}, ensure_ascii=False))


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


def fail(errors, message):
    errors.append(message)


def validate_decisions(inventory, decisions):
    errors = []
    records = inventory["records"]
    by_id = {item["record_id"]: item for item in records}
    if not isinstance(decisions, list):
        return ["decisions must be a JSON array"], {}
    seen = set()
    checked = {}
    for position, item in enumerate(decisions, 1):
        if not isinstance(item, dict):
            fail(errors, f"decision #{position}: not an object")
            continue
        record_id = clean_text(item.get("record_id"))
        if record_id not in by_id:
            fail(errors, f"decision #{position}: unknown record_id {record_id!r}")
            continue
        if record_id in seen:
            fail(errors, f"{record_id}: duplicate decision")
            continue
        seen.add(record_id)
        checked[record_id] = item
        if item.get("decision") not in DECISIONS:
            fail(errors, f"{record_id}: invalid decision")
        if item.get("relation") not in RELATIONS:
            fail(errors, f"{record_id}: invalid relation")
        if item.get("evidence_role") not in ROLES:
            fail(errors, f"{record_id}: invalid evidence_role")
        if item.get("decision") == "keep" and item.get("relation") == "unrelated":
            fail(errors, f"{record_id}: unrelated record cannot be kept")
        if item.get("decision") == "exclude" and not clean_text(item.get("exclusion_reason")):
            fail(errors, f"{record_id}: exclusion_reason required")
        if not clean_text(item.get("rationale")):
            fail(errors, f"{record_id}: rationale required")
        if item.get("decision") == "pending" and not item.get("uncertainty"):
            fail(errors, f"{record_id}: pending requires uncertainty")
        scores = item.get("scores")
        if not isinstance(scores, dict):
            fail(errors, f"{record_id}: scores object required")
        else:
            for dimension in ("question", "object", "method", "evidence", "scope"):
                value = scores.get(dimension)
                if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 4:
                    fail(errors, f"{record_id}: scores.{dimension} must be integer 0..4")
        confidence = item.get("confidence")
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) or not 0 <= confidence <= 1:
            fail(errors, f"{record_id}: confidence must be number 0..1")
        action = item.get("duplicate_action")
        if action not in DUPLICATE_ACTIONS and action != "unreviewed":
            fail(errors, f"{record_id}: invalid duplicate_action")
        if action == "unreviewed":
            fail(errors, f"{record_id}: duplicate candidate remains unreviewed")
        canonical = clean_text(item.get("canonical_record_id"))
        if canonical not in by_id:
            fail(errors, f"{record_id}: canonical_record_id must reference an input record")
        if action in {"unique", "canonical", "same_study_distinct_report"} and canonical != record_id:
            fail(errors, f"{record_id}: {action} requires canonical_record_id=self")
        if action == "variant" and canonical == record_id:
            fail(errors, f"{record_id}: variant cannot be its own canonical record")
        conflict = item.get("conflict")
        if not isinstance(conflict, dict) or conflict.get("status") not in CONFLICT_STATUSES:
            fail(errors, f"{record_id}: invalid conflict.status")
        elif conflict["status"] == "unresolved":
            affects_decision = conflict.get("affects_decision")
            if not isinstance(affects_decision, bool):
                fail(errors, f"{record_id}: unresolved conflict requires boolean affects_decision")
            elif affects_decision and item.get("decision") != "pending":
                fail(errors, f"{record_id}: decision-affecting unresolved conflict must remain pending")
        evidence = item.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            fail(errors, f"{record_id}: at least one literal evidence item required")
            continue
        for evidence_index, proof in enumerate(evidence, 1):
            if not isinstance(proof, dict):
                fail(errors, f"{record_id}: evidence #{evidence_index} not an object")
                continue
            quote = proof.get("quote")
            field = proof.get("field")
            if proof.get("source_path") != by_id[record_id]["source_path"]:
                fail(errors, f"{record_id}: evidence source_path does not match the original record")
            if not isinstance(quote, str) or not quote.strip():
                fail(errors, f"{record_id}: empty evidence quote")
                continue
            matches = field_strings(by_id[record_id]["original"], field)
            if not any(quote in source for _, source in matches):
                fail(errors, f"{record_id}: quote not found verbatim in original field {field!r}")
    missing = sorted(set(by_id) - seen)
    extra = sorted(seen - set(by_id))
    if missing:
        fail(errors, "missing decisions: " + ", ".join(missing))
    if extra:
        fail(errors, "extra decisions: " + ", ".join(extra))
    groups = defaultdict(list)
    for item in checked.values():
        if clean_text(item.get("duplicate_group_id")):
            groups[item["duplicate_group_id"]].append(item)
    for item in decisions:
        if not isinstance(item, dict):
            continue
        record_id = clean_text(item.get("record_id"))
        canonical = clean_text(item.get("canonical_record_id"))
        action = item.get("duplicate_action")
        if action in {"canonical", "variant"} and canonical in checked:
            if item.get("duplicate_group_id") != checked[canonical].get("duplicate_group_id"):
                fail(errors, f"{record_id}: canonical record is outside its duplicate candidate group")
        if action == "variant":
            target = checked.get(canonical)
            if target is not None and target.get("duplicate_action") != "canonical":
                fail(errors, f"{record_id}: variant must point to a canonical record")
            if item.get("decision") != "exclude" or item.get("exclusion_reason") != "duplicate_variant":
                fail(errors, f"{record_id}: variant must remain in audit as exclude/duplicate_variant")
    for group_id, members in groups.items():
        versions = [item for item in members if item.get("duplicate_action") in {"canonical", "variant"}]
        canonicals = [item for item in versions if item.get("duplicate_action") == "canonical"]
        if versions and len(canonicals) != 1:
            fail(errors, f"{group_id}: version group must contain exactly one canonical record")
    return errors, checked


def score_of(item):
    scores = item["scores"]
    return 7 * scores["question"] + 5 * scores["object"] + 5 * scores["method"] + 4 * scores["evidence"] + 4 * scores["scope"]


def command_rank(args):
    inventory = read_json(args.inventory)
    if inventory.get("candidate_selection_verified") is not True:
        print(json.dumps({"status": "invalid", "errors": ["candidate_selection_verified must be true after comparing candidate_source_path and every raw candidate with the input"]}, ensure_ascii=False))
        raise SystemExit(1)
    if args.k is not None and args.k < 0:
        print(json.dumps({"status": "invalid", "errors": ["k must be >= 0"]}, ensure_ascii=False))
        raise SystemExit(1)
    decisions = read_json(args.decisions)
    errors, checked = validate_decisions(inventory, decisions)
    if errors:
        print(json.dumps({"status": "invalid", "error_count": len(errors), "errors": errors[:30]}, ensure_ascii=False, indent=2))
        raise SystemExit(1)
    positions = {item["record_id"]: item["input_index"] for item in inventory["records"]}
    titles = {item["record_id"]: normalized_title(item["title"]) for item in inventory["records"]}
    decision_order = {"keep": 0, "pending": 1, "exclude": 2}
    relation_order = {"direct": 0, "indirect": 1, "unrelated": 2}
    action_order = {"canonical": 0, "unique": 0, "same_study_distinct_report": 0, "variant": 1}
    families = defaultdict(list)
    for item in decisions:
        family_id = item["canonical_record_id"] if item["duplicate_action"] in {"canonical", "variant"} else item["record_id"]
        families[family_id].append(item)

    def family_key(family):
        canonical = next((item for item in family if item["record_id"] == family[0]["canonical_record_id"]), family[0])
        return (decision_order[canonical["decision"]], relation_order[canonical["relation"]], -score_of(canonical), -float(canonical["confidence"]), titles[canonical["record_id"]], positions[canonical["record_id"]])

    ordered = []
    for family in sorted(families.values(), key=family_key):
        family.sort(key=lambda item: (action_order[item["duplicate_action"]], decision_order[item["decision"]], relation_order[item["relation"]], -score_of(item), -float(item["confidence"]), titles[item["record_id"]], positions[item["record_id"]]))
        ordered.extend(family)
    ranked = []
    tie_groups = defaultdict(list)
    for rank, item in enumerate(ordered, 1):
        score = score_of(item)
        output = dict(item)
        output["rank"] = rank
        output["priority_score"] = score
        output["score_formula"] = "7*question + 5*object + 5*method + 4*evidence + 4*scope; each dimension integer 0..4"
        output["tie_break_rule"] = "decision, relation, score, confidence, normalized title, original input index"
        ranked.append(output)
        tie_groups[(item["decision"], item["relation"], score)].append(item["record_id"])
    primary = [item["record_id"] for item in ranked if item["decision"] == "keep" and item["duplicate_action"] != "variant"]
    if args.k is not None:
        primary = primary[:args.k]
    summary = {
        "input_count": inventory["candidate_count"],
        "decision_count": len(ranked),
        "keep_count": sum(item["decision"] == "keep" for item in ranked),
        "pending_count": sum(item["decision"] == "pending" for item in ranked),
        "exclude_count": sum(item["decision"] == "exclude" for item in ranked),
        "primary_count": len(primary),
        "requested_k": args.k,
        "k_rule": "Among keep decisions, take canonical/unique/direct or indirect reports before variants; preserve order." if args.k is not None else "No truncation requested; return all decisions.",
    }
    result = {
        "case_id": inventory["case_id"],
        "status": "complete",
        "summary": summary,
        "ranking_policy": {"scale": "0-100", "weights": {"question": 7, "object": 5, "method": 5, "evidence": 4, "scope": 4}, "dimension_range": "0-4", "ties": "Preserve explicit tie groups; apply stated deterministic tie-break only for display order."},
        "primary_records": primary,
        "pending_records": [item["record_id"] for item in ranked if item["decision"] == "pending"],
        "excluded_records": [item["record_id"] for item in ranked if item["decision"] == "exclude"],
        "ties": [{"decision": key[0], "relation": key[1], "priority_score": key[2], "record_ids": values} for key, values in sorted(tie_groups.items(), key=lambda pair: str(pair[0])) if len(values) > 1],
        "ranked_records": ranked,
        "uncertainty": [{"record_id": item["record_id"], "issues": item["uncertainty"], "conflict": item["conflict"]} for item in ranked if item["uncertainty"] or item["conflict"]["status"] != "none"],
    }
    write_json(args.out, result)
    print(json.dumps({"status": "ok", "candidate_count": len(ranked), "summary": summary, "ranked_output": args.out}, ensure_ascii=False))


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


def matches_json_type(value, expected):
    types = {
        "object": dict,
        "array": list,
        "string": str,
        "boolean": bool,
        "null": type(None),
    }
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
        fail(errors, f"{path}: schema forbids value")
        return
    if not isinstance(schema, dict):
        fail(errors, f"{path}: schema must be an object or boolean")
        return
    if "$ref" in schema:
        reference = schema["$ref"]
        if not isinstance(reference, str) or not reference.startswith("#/"):
            fail(errors, f"{path}: only local JSON Schema references are supported")
            return
        target = root
        for token in reference[2:].split("/"):
            token = token.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or token not in target:
                fail(errors, f"{path}: unresolved schema reference {reference}")
                return
            target = target[token]
        validate_schema(value, target, path, errors, root)
        return
    for part in schema.get("allOf", []):
        validate_schema(value, part, path, errors, root)
    for keyword, required_matches in (("anyOf", 1), ("oneOf", 1)):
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
                fail(errors, f"{path}: {keyword} did not match the required branches")
    expected = schema.get("type")
    if expected is not None:
        expected_types = expected if isinstance(expected, list) else [expected]
        if not any(matches_json_type(value, item) for item in expected_types):
            fail(errors, f"{path}: expected type {expected}, got {type(value).__name__}")
            return
    if "enum" in schema and value not in schema["enum"]:
        fail(errors, f"{path}: value is not in enum")
    if "const" in schema and value != schema["const"]:
        fail(errors, f"{path}: value does not match const")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            fail(errors, f"{path}: shorter than minLength")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            fail(errors, f"{path}: longer than maxLength")
        if "pattern" in schema:
            try:
                if not re.search(schema["pattern"], value):
                    fail(errors, f"{path}: does not match pattern")
            except re.error:
                fail(errors, f"{path}: invalid schema pattern")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            fail(errors, f"{path}: below minimum")
        if "maximum" in schema and value > schema["maximum"]:
            fail(errors, f"{path}: above maximum")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            fail(errors, f"{path}: fewer than minItems")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            fail(errors, f"{path}: more than maxItems")
        items = schema.get("items")
        if isinstance(items, dict) or isinstance(items, bool):
            for index, child in enumerate(value):
                validate_schema(child, items, f"{path}[{index}]", errors, root)
        elif isinstance(items, list):
            for index, child_schema in enumerate(items[:len(value)]):
                validate_schema(value[index], child_schema, f"{path}[{index}]", errors, root)
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                fail(errors, f"{path}: missing required property {key}")
        properties = schema.get("properties", {})
        if isinstance(properties, dict):
            for key, child_schema in properties.items():
                if key in value:
                    validate_schema(value[key], child_schema, f"{path}.{key}", errors, root)
            if schema.get("additionalProperties") is False:
                for key in set(value) - set(properties):
                    fail(errors, f"{path}: additional property forbidden: {key}")


def identifier_aliases(inventory):
    aliases = defaultdict(set)
    for item in inventory["records"]:
        aliases[item["record_id"]].add(item["record_id"])
        aliases[clean_text(item["input_id"])].add(item["record_id"])
    return aliases


def resolve_entry_id(entry, aliases):
    if not isinstance(entry, dict):
        return None
    for key in ("record_id", "input_id", "candidate_id", "paper_id", "id"):
        alias = clean_text(entry.get(key))
        matches = aliases.get(alias, set())
        if alias and len(matches) == 1:
            return next(iter(matches))
    return None


def command_check(args):
    result = read_json(args.result)
    inventory = read_json(args.inventory)
    ranked = read_json(args.ranked)
    errors = []
    warnings = []
    if inventory.get("candidate_selection_verified") is not True:
        fail(errors, "candidate source has not been explicitly verified")
    if not isinstance(ranked, dict) or not isinstance(ranked.get("ranked_records"), list):
        fail(errors, "ranked audit must contain ranked_records array")
        ranked_records = []
    else:
        ranked_records = ranked["ranked_records"]
    rank_errors, decisions_by_id = validate_decisions(inventory, ranked_records)
    errors.extend(f"ranked audit: {message}" for message in rank_errors)
    if ranked.get("case_id") != inventory.get("case_id"):
        fail(errors, "ranked audit case_id does not match input")
    summary = ranked.get("summary", {})
    if not isinstance(summary, dict):
        fail(errors, "ranked audit summary must be an object")
        summary = {}
    if summary.get("input_count") != inventory.get("candidate_count") or summary.get("decision_count") != len(ranked_records):
        fail(errors, "ranked audit counts do not cover the inventory")
    for index, item in enumerate(ranked_records, 1):
        if not isinstance(item, dict):
            continue
        if item.get("rank") != index:
            fail(errors, f"ranked audit: invalid rank at position {index}")
        if isinstance(item, dict) and isinstance(item.get("scores"), dict):
            try:
                if item.get("priority_score") != score_of(item):
                    fail(errors, f"ranked audit: invalid priority_score for {item.get('record_id')}")
            except (KeyError, TypeError):
                fail(errors, f"ranked audit: invalid score fields at position {index}")
    expected_primary = [item.get("record_id") for item in ranked_records if isinstance(item, dict) and item.get("decision") == "keep" and item.get("duplicate_action") != "variant"]
    requested_k = summary.get("requested_k")
    if requested_k is not None and (not isinstance(requested_k, int) or isinstance(requested_k, bool) or requested_k < 0):
        fail(errors, "ranked audit requested_k must be null or an integer >= 0")
        requested_k = None
    if requested_k is not None:
        expected_primary = expected_primary[:requested_k]
    if ranked.get("primary_records") != expected_primary:
        fail(errors, "ranked audit primary_records violate decisions or k")
    if not isinstance(result, dict):
        fail(errors, "result.json must contain a JSON object")
    else:
        if "case_id" not in result:
            fail(errors, "missing case_id")
        elif inventory["case_id"] and result["case_id"] != inventory["case_id"]:
            fail(errors, "case_id does not match input")
        status = result.get("status", result.get("run_status"))
        if not clean_text(status):
            fail(errors, "missing honest status field")
        elif clean_text(status).casefold() in {"partial", "incomplete", "failed", "running", "pending"}:
            fail(errors, "partial or unfinished result cannot pass final delivery check")
        if not any(key in result for key in ("uncertainty", "uncertainties", "limitations")):
            warnings.append("no recognizable uncertainty/limitations field; confirm output_contract")
        contract = inventory.get("output_contract")
        if isinstance(contract, dict) and any(key in contract for key in ("type", "properties", "required", "items", "$ref", "oneOf", "anyOf", "allOf")):
            validate_schema(result, contract, "$", errors)
        elif isinstance(contract, dict):
            warnings.append("output_contract is not machine-readable JSON Schema; manually verify every original field and nested type")
        else:
            warnings.append("no machine-readable output_contract; manually verify every original required field")
        aliases = identifier_aliases(inventory)
        result_strings = set(scalar_strings(result))
        for item in inventory["records"]:
            if item["record_id"] not in result_strings and clean_text(item["input_id"]) not in result_strings:
                fail(errors, f"result.json has no traceable identifier for {item['record_id']}")
        if "ranked_records" in result:
            entries = result["ranked_records"]
            if not isinstance(entries, list):
                fail(errors, "result.ranked_records must be an array")
            else:
                if len(entries) != inventory["candidate_count"]:
                    fail(errors, f"result.ranked_records covers {len(entries)} of {inventory['candidate_count']} candidates")
                result_order = []
                for index, entry in enumerate(entries, 1):
                    record_id = resolve_entry_id(entry, aliases)
                    if record_id is None:
                        fail(errors, f"result.ranked_records[{index - 1}] has no unambiguous original identifier")
                        continue
                    result_order.append(record_id)
                    decision = decisions_by_id.get(record_id)
                    if decision is None:
                        continue
                    if "decision" in entry and entry["decision"] != decision["decision"]:
                        fail(errors, f"result decision mismatch for {record_id}")
                    if "relation" in entry and entry["relation"] != decision["relation"]:
                        fail(errors, f"result relation mismatch for {record_id}")
                    entry_strings = scalar_strings(entry)
                    quotes = [proof["quote"] for proof in decision["evidence"]]
                    if not any(any(quote in text for text in entry_strings) for quote in quotes):
                        fail(errors, f"result has no verbatim evidence quote for {record_id}")
                    reason_keys = ("rationale", "reason", "justification", "explanation", "decision_reason", "筛选理由", "理由")
                    if not any(clean_text(entry.get(key)) for key in reason_keys):
                        fail(errors, f"result has no decision rationale for {record_id}")
                    if "evidence" in entry and not entry["evidence"]:
                        fail(errors, f"result has empty evidence for {record_id}")
                if len(result_order) == len(entries) and result_order != [item.get("record_id") if isinstance(item, dict) else None for item in ranked_records]:
                    fail(errors, "result.ranked_records order differs from the validated ranking")
        else:
            warnings.append("result has no standard ranked_records array; per-record decision semantics need manual verification")
        if "primary_records" in result:
            primary_entries = result["primary_records"]
            if not isinstance(primary_entries, list):
                fail(errors, "result.primary_records must be an array")
            else:
                mapped_primary = []
                for entry in primary_entries:
                    if isinstance(entry, dict):
                        resolved = resolve_entry_id(entry, aliases)
                    else:
                        matches = aliases.get(clean_text(entry), set())
                        resolved = next(iter(matches)) if len(matches) == 1 else None
                    if resolved is None:
                        fail(errors, "result.primary_records contains an unknown or ambiguous identifier")
                    else:
                        mapped_primary.append(resolved)
                if mapped_primary != expected_primary:
                    fail(errors, "result.primary_records differ from validated primary records")
    status = "invalid" if errors else "checked_with_warnings" if warnings else "checked"
    print(json.dumps({"status": status, "errors": errors[:60], "error_count": len(errors), "warnings": warnings}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Evidence-bound literature screening and deterministic ranking")
    subparsers = parser.add_subparsers(dest="command", required=True)
    extract = subparsers.add_parser("extract")
    extract.add_argument("--case", required=True)
    extract.add_argument("--out", required=True)
    extract.add_argument("--candidate-path")
    extract.set_defaults(func=command_extract)
    rank = subparsers.add_parser("rank")
    rank.add_argument("--inventory", required=True)
    rank.add_argument("--decisions", required=True)
    rank.add_argument("--out", required=True)
    rank.add_argument("--k", type=int, default=None)
    rank.set_defaults(func=command_rank)
    check = subparsers.add_parser("check")
    check.add_argument("--result", required=True)
    check.add_argument("--inventory", required=True)
    check.add_argument("--ranked", required=True)
    check.set_defaults(func=command_check)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as error:
        print(json.dumps({"status": "error", "message": str(error)}, ensure_ascii=False))
        raise SystemExit(2)


if __name__ == "__main__":
    main()
