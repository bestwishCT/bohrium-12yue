#!/usr/bin/env python3
"""Incremental literature tracking: window continuity, dedup keys, version chains,
alert suppression and replayable snapshots. Python 3.9+ standard library only.

Subcommands: extract -> diff -> check. Deterministic and offline.
"""
import argparse
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

RELEVANCES = {"relevant", "off_topic", "uncertain"}
DISPOSITIONS = {"new", "version_update", "late_backfill", "duplicate_suppressed", "retraction_notice", "correction_notice", "undated_hold", "out_of_window", "off_topic"}
ALERT_CATEGORIES = ("retraction_notice", "correction_notice", "version_update", "new", "late_backfill")
ALERT_PRIORITY = {name: index for index, name in enumerate(ALERT_CATEGORIES)}
SEEN_DISPOSITIONS = {"new", "version_update", "late_backfill", "duplicate_suppressed", "retraction_notice", "correction_notice"}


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


def normalized_title(value):
    value = unicodedata.normalize("NFKC", clean_text(value)).casefold()
    return "".join(char for char in value if char.isalnum())


def normalized_doi(value):
    value = clean_text(value).casefold()
    value = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", value)
    value = re.sub(r"^doi:\s*", "", value)
    return value.rstrip(" .;,)\]")


def arxiv_base(value):
    text = clean_text(value).casefold()
    text = re.sub(r"^arxiv:\s*", "", text)
    match = re.match(r"^(\d{4}\.\d{4,5}|[a-z][a-z-]*(?:\.[a-z]{2})?/\d{7})(v\d+)?$", text)
    return match.group(1) if match else ""


def arxiv_version(value):
    match = re.search(r"v(\d+)$", clean_text(value).casefold())
    return int(match.group(1)) if match else 0


def parse_utc(value, label):
    text = clean_text(value)
    if not text:
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}$", text):
        text += "T00:00:00+00:00"
    parsed = datetime.fromisoformat(text.replace("Z", "+00:00").replace("z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{label}: timestamp {value!r} must carry a timezone offset or Z (date-only means UTC midnight)")
    return parsed.astimezone(timezone.utc)


def iso_utc(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ") if moment else None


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


def first_value(record, keys):
    for key in keys:
        if key in record and clean_text(record[key]):
            return clean_text(record[key])
    return ""


def record_keys(raw, record_id):
    id_keys = []
    doi = normalized_doi(first_value(raw, ("doi", "DOI")))
    if doi:
        id_keys.append(doi)
    base = arxiv_base(first_value(raw, ("arxiv_id", "arxiv", "eprint")))
    if base and base not in id_keys:
        id_keys.append(base)
    title = first_value(raw, ("title", "paper_title", "name", "标题"))
    title_key = normalized_title(title)
    keys = list(id_keys)
    if len(title_key) >= 12 and title_key not in keys:
        keys.append(title_key)
    if not keys:
        keys.append(record_id)
        title_key = ""
    return keys, id_keys, title_key


def normalize_year(value):
    match = re.search(r"(18|19|20)\d{2}", clean_text(value))
    return match.group(0) if match else ""


def record_version(raw):
    explicit = raw.get("version")
    if isinstance(explicit, int) and not isinstance(explicit, bool) and explicit >= 1:
        return explicit
    version = arxiv_version(first_value(raw, ("arxiv_id", "arxiv", "eprint")))
    return version if version >= 1 else 1


def record_flags(raw):
    status = " ".join(clean_text(raw.get(key)) for key in ("status", "publication_status", "record_status")).casefold()
    return {"retracted": "retract" in status, "correction": any(word in status for word in ("corrigendum", "erratum", "correction"))}


def locate_records(case):
    choices = []
    for path, value in iter_nodes(case):
        if isinstance(value, list) and value and all(isinstance(item, dict) for item in value):
            attributed = sum(bool(first_value(item, ("title", "paper_title", "name", "标题", "doi", "DOI", "arxiv_id"))) for item in value)
            if attributed:
                hints = ("current", "result", "record", "fetch", "paper", "candidate")
                score = attributed * 10 + len(value) + (20 if any(hint in path.casefold() for hint in hints) else 0)
                choices.append((score, len(path), path, value))
    if not choices:
        for path, value in iter_nodes(case):
            if isinstance(value, list) and not value and path.rsplit(".", 1)[-1] in {"current_results", "records", "results", "current"}:
                return path, value
        raise ValueError("Cannot locate current results; rerun with --records-path JSON path")
    _, _, path, value = max(choices, key=lambda item: (item[0], -item[1]))
    return path, value


def command_extract(args):
    case = read_json(args.case)
    if not isinstance(case, dict):
        raise ValueError("case must be a JSON object")
    subscription = case.get("subscription") or {}
    window = subscription.get("window") or {}
    start = parse_utc(window.get("start"), "subscription.window.start")
    end = parse_utc(window.get("end"), "subscription.window.end")
    if start is None or end is None:
        raise ValueError("subscription.window.start and end are required")
    if end <= start:
        raise ValueError("subscription.window.end must be strictly after start")
    policy = subscription.get("alert_policy") or {}
    max_alerts = policy.get("max_alerts", 20)
    if not isinstance(max_alerts, int) or isinstance(max_alerts, bool) or max_alerts < 0:
        raise ValueError("alert_policy.max_alerts must be an integer >= 0")
    previous = case.get("previous_snapshot") or {}
    watermark = parse_utc(previous.get("watermark"), "previous_snapshot.watermark") if previous.get("watermark") else None
    first_run = watermark is None
    seen = []
    for entry in previous.get("seen", []) if isinstance(previous.get("seen", []), list) else []:
        if not isinstance(entry, dict) or not clean_text(entry.get("key")):
            raise ValueError("previous_snapshot.seen entries require a non-empty key")
        version = entry.get("version", 1)
        if not isinstance(version, int) or isinstance(version, bool) or version < 1:
            raise ValueError(f"seen entry {entry.get('key')!r}: version must be an integer >= 1")
        seen.append({
            "key": clean_text(entry["key"]),
            "aliases": sorted({clean_text(a) for a in entry.get("aliases", []) if clean_text(a)}),
            "id_keys": sorted({clean_text(a) for a in entry.get("id_keys", []) if clean_text(a)}),
            "version": version,
            "year": normalize_year(entry.get("year")),
            "retracted_alerted": bool(entry.get("retracted_alerted", False)),
            "first_seen_window": clean_text(entry.get("first_seen_window")),
        })
    if args.records_path:
        raw_records = resolve_path(case, args.records_path)
        if not isinstance(raw_records, list) or not all(isinstance(item, dict) for item in raw_records):
            raise ValueError("--records-path must identify an array of objects")
        records_path = args.records_path
    else:
        records_path, raw_records = locate_records(case)
    records = []
    for index, raw in enumerate(raw_records):
        record_id = f"R{index + 1:03d}"
        keys, id_keys, title_key = record_keys(raw, record_id)
        indexed = parse_utc(first_value(raw, ("indexed_date", "indexed", "date_indexed", "index_date")), f"{record_id}.indexed_date") if first_value(raw, ("indexed_date", "indexed", "date_indexed", "index_date")) else None
        records.append({
            "record_id": record_id,
            "source_path": f"{records_path}[{index}]",
            "raw": raw,
            "title": first_value(raw, ("title", "paper_title", "name", "标题")),
            "keys": keys,
            "id_keys": id_keys,
            "title_key": title_key,
            "key": keys[0],
            "year": normalize_year(first_value(raw, ("year", "publication_year", "published_year", "年份"))),
            "version": record_version(raw),
            "indexed_utc": iso_utc(indexed),
            "flags": record_flags(raw),
            "date_missing": indexed is None,
        })
    case_id = clean_text(case.get("case_id")) or clean_text(case.get("id"))
    inventory = {
        "case_id": case_id,
        "records_source_path": records_path,
        "records_path_is_explicit": bool(args.records_path),
        "inventory_verified": False,
        "output_contract": case.get("output_contract"),
        "subscription": {
            "topic": clean_text(subscription.get("topic")),
            "sources": subscription.get("sources", []),
            "queries": subscription.get("queries", []),
            "window_start_utc": iso_utc(start),
            "window_end_utc": iso_utc(end),
            "allow_backfill": bool(subscription.get("allow_backfill", False)),
            "max_alerts": max_alerts,
        },
        "first_run": first_run,
        "previous_watermark_utc": iso_utc(watermark),
        "seen": sorted(seen, key=lambda entry: entry["key"]),
        "record_count": len(records),
        "records": records,
    }
    template = [{"record_id": item["record_id"], "relevance": "unreviewed", "quote": item["title"], "rationale": ""} for item in records]
    write_json(args.out + "/inventory.json", inventory)
    write_json(args.out + "/relevance.template.json", template)
    print(json.dumps({"status": "extracted", "requires_inventory_verification": True, "case_id": case_id, "records_source_path": records_path, "record_count": len(records), "window_utc": [iso_utc(start), iso_utc(end)], "first_run": first_run, "inventory": args.out + "/inventory.json", "relevance_template": args.out + "/relevance.template.json"}, ensure_ascii=False))


def validate_relevance(inventory, relevance):
    errors = []
    by_id = {item["record_id"]: item for item in inventory["records"]}
    if not isinstance(relevance, list):
        return ["relevance must be a JSON array"], {}
    seen = set()
    checked = {}
    for position, entry in enumerate(relevance, 1):
        if not isinstance(entry, dict):
            errors.append(f"relevance #{position}: not an object")
            continue
        rid = clean_text(entry.get("record_id"))
        if rid not in by_id:
            errors.append(f"relevance #{position}: unknown record_id {rid!r}")
            continue
        if rid in seen:
            errors.append(f"{rid}: duplicate relevance entry")
            continue
        seen.add(rid)
        value = entry.get("relevance")
        if value not in RELEVANCES:
            errors.append(f"{rid}: relevance must be one of {sorted(RELEVANCES)} (template 'unreviewed' must be replaced)")
            continue
        quote = entry.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            errors.append(f"{rid}: verbatim evidence quote required")
            continue
        if not any(quote in text for text in scalar_strings(by_id[rid]["raw"])):
            errors.append(f"{rid}: quote not found verbatim in the raw record")
        if value in {"off_topic", "uncertain"} and not clean_text(entry.get("rationale")):
            errors.append(f"{rid}: {value} requires a rationale")
        checked[rid] = entry
    missing = sorted(set(by_id) - seen)
    if missing:
        errors.append("missing relevance entries: " + ", ".join(missing))
    return errors, checked


def continuity_check(inventory):
    subscription = inventory["subscription"]
    start = parse_utc(subscription["window_start_utc"], "window_start")
    watermark = parse_utc(inventory["previous_watermark_utc"], "watermark") if inventory["previous_watermark_utc"] else None
    if watermark is None:
        return True, "first run: no previous watermark; window start defines the baseline"
    if start == watermark:
        return True, "window start equals previous watermark: continuous, no gap and no overlap"
    if subscription["allow_backfill"]:
        kind = "overlap backfill" if start < watermark else "gap backfill"
        return True, f"{kind} declared via allow_backfill: window start {iso_utc(start)} vs previous watermark {iso_utc(watermark)}; the affected interval must be re-checked for missed or duplicated items"
    if start < watermark:
        return False, "window overlaps the previous watermark; rerunning it would re-alert seen items. Set allow_backfill only for a deliberate, documented backfill"
    return False, "window start is after the previous watermark; the interval between them would be silently skipped. Close the gap or declare allow_backfill with a documented reason"


def seen_match(record, seen_entries):
    """Identifier match first; title-only match additionally requires equal non-empty years."""
    id_keys = set(record["id_keys"])
    if id_keys:
        for entry in seen_entries:
            if id_keys & set(entry.get("id_keys", [])):
                return entry
    if record["title_key"] and record["year"]:
        for entry in seen_entries:
            if record["title_key"] in ({entry["key"]} | set(entry["aliases"])) and entry.get("year") == record["year"]:
                return entry
    return None


def compute_increment(inventory, relevance_by_id):
    subscription = inventory["subscription"]
    start = parse_utc(subscription["window_start_utc"], "window_start")
    end = parse_utc(subscription["window_end_utc"], "window_end")
    continuous, continuity_note = continuity_check(inventory)
    if not continuous:
        raise ValueError(continuity_note)
    seen_entries = [dict(entry) for entry in inventory["seen"]]
    records_out = []
    alert_candidates = []
    new_seen = {entry["key"]: dict(entry) for entry in seen_entries}
    for record in inventory["records"]:
        relevance = relevance_by_id[record["record_id"]]
        indexed = parse_utc(record["indexed_utc"], "indexed") if record["indexed_utc"] else None
        matched = seen_match(record, seen_entries)
        if relevance["relevance"] == "off_topic":
            disposition, reason = "off_topic", "judged off-topic for the subscription; excluded from alerts and from the snapshot"
        elif record["flags"]["retracted"]:
            if matched is not None and matched.get("retracted_alerted"):
                disposition, reason = "duplicate_suppressed", "retraction of this work was already alerted in a previous window; notice suppressed"
            else:
                disposition, reason = "retraction_notice", "record carries a retraction status; alert regardless of prior sighting"
        elif record["flags"]["correction"]:
            disposition, reason = "correction_notice", "record is a correction/corrigendum/erratum; alert as a notice, not as a new discovery"
        elif indexed is None:
            disposition, reason = "undated_hold", "no parseable indexed date; held for manual review instead of being guessed into the window"
        elif indexed >= end:
            disposition, reason = "out_of_window", "indexed at or after window end (half-open window); left for the next window"
        elif matched is not None:
            if record["version"] > matched["version"]:
                disposition, reason = "version_update", f"work already seen at version {matched['version']}; this is version {record['version']}"
            else:
                disposition, reason = "duplicate_suppressed", "dedup key already present in the previous snapshot at an equal or newer version; alert suppressed"
        elif indexed < start:
            disposition, reason = "late_backfill", "indexed before window start but never seen: late indexing backfill, reported separately from new items"
        else:
            disposition, reason = "new", "dedup key unseen and indexed inside [start, end)"
        work_key = matched["key"] if matched is not None and disposition in {"version_update", "duplicate_suppressed"} else record["key"]
        records_out.append({
            "record_id": record["record_id"],
            "source_path": record["source_path"],
            "relevance": relevance["relevance"],
            "disposition": disposition,
            "key": record["key"],
            "work_key": work_key,
            "version": record["version"],
            "indexed_utc": record["indexed_utc"],
            "reason": reason,
            "evidence": {"quote": relevance["quote"]},
        })
        if disposition in ALERT_CATEGORIES:
            alert_candidates.append({"work_key": work_key, "category": disposition, "record_id": record["record_id"], "indexed_utc": record["indexed_utc"] or "", "title": record["title"], "needs_review": relevance["relevance"] == "uncertain"})
        if disposition in SEEN_DISPOSITIONS and relevance["relevance"] != "off_topic":
            target_key = work_key
            entry = new_seen.get(target_key)
            if entry is None:
                entry = {"key": target_key, "aliases": [], "id_keys": [], "version": record["version"], "year": record["year"], "retracted_alerted": False, "first_seen_window": subscription["window_start_utc"]}
                new_seen[target_key] = entry
            entry["version"] = max(entry["version"], record["version"])
            entry["aliases"] = sorted((set(entry["aliases"]) | set(record["keys"])) - {entry["key"]})
            entry["id_keys"] = sorted(set(entry.get("id_keys", [])) | set(record["id_keys"]))
            entry["year"] = entry.get("year") or record["year"]
            if disposition == "retraction_notice":
                entry["retracted_alerted"] = True
    groups = {}
    for candidate in alert_candidates:
        group = groups.setdefault(candidate["work_key"], {"work_key": candidate["work_key"], "category": candidate["category"], "record_ids": [], "indexed_utc": candidate["indexed_utc"], "title": candidate["title"], "needs_review": False})
        if ALERT_PRIORITY[candidate["category"]] < ALERT_PRIORITY[group["category"]]:
            group["category"] = candidate["category"]
            group["title"] = candidate["title"]
            group["indexed_utc"] = candidate["indexed_utc"]
        group["record_ids"].append(candidate["record_id"])
        group["needs_review"] = group["needs_review"] or candidate["needs_review"]
    ordered = sorted(groups.values(), key=lambda group: (ALERT_PRIORITY[group["category"]], group["indexed_utc"], group["work_key"]))
    max_alerts = subscription["max_alerts"]
    alerts = [{"alert_id": f"A{index + 1:03d}", **group} for index, group in enumerate(ordered[:max_alerts])]
    deferred = ordered[max_alerts:]
    summary = {"record_count": len(records_out), "alert_count": len(alerts), "deferred_count": len(deferred)}
    for disposition in sorted(DISPOSITIONS):
        summary[disposition] = sum(item["disposition"] == disposition for item in records_out)
    uncertainty = []
    if not inventory["first_run"] and subscription["allow_backfill"] and parse_utc(subscription["window_start_utc"], "s") != parse_utc(inventory["previous_watermark_utc"], "w"):
        uncertainty.append(continuity_note)
    for item in records_out:
        if item["disposition"] == "undated_hold":
            uncertainty.append(f"{item['record_id']}: indexed date missing or unparseable; held for manual review, not alerted")
        if item["disposition"] == "out_of_window":
            uncertainty.append(f"{item['record_id']}: indexed after window end; belongs to a later window")
        if item["relevance"] == "uncertain":
            uncertainty.append(f"{item['record_id']}: relevance uncertain; conservatively tracked, alert flagged needs_review")
    if deferred:
        uncertainty.append(f"{len(deferred)} alert groups deferred by max_alerts={max_alerts}; they are listed, not dropped")
    if not records_out:
        uncertainty.append("empty current window: no records fetched; watermark still advances and the snapshot is unchanged except for continuity")
    new_snapshot = {"watermark": subscription["window_end_utc"], "seen": sorted(new_seen.values(), key=lambda entry: entry["key"])}
    return {
        "case_id": inventory["case_id"],
        "status": "complete",
        "window": {"start_utc": subscription["window_start_utc"], "end_utc": subscription["window_end_utc"], "boundary_rule": "[start, end) in UTC; date-only timestamps mean UTC midnight"},
        "continuity": {"first_run": inventory["first_run"], "previous_watermark_utc": inventory["previous_watermark_utc"], "note": continuity_note},
        "summary": summary,
        "records": records_out,
        "alerts": alerts,
        "deferred": deferred,
        "new_snapshot": new_snapshot,
        "uncertainty": uncertainty,
    }


def command_diff(args):
    inventory = read_json(args.inventory)
    if inventory.get("inventory_verified") is not True:
        print(json.dumps({"status": "invalid", "errors": ["inventory_verified must be true after comparing subscription, window, snapshot and every raw record with the input"]}, ensure_ascii=False))
        raise SystemExit(1)
    relevance = read_json(args.relevance)
    errors, checked = validate_relevance(inventory, relevance)
    if errors:
        print(json.dumps({"status": "invalid", "error_count": len(errors), "errors": errors[:40]}, ensure_ascii=False, indent=2))
        raise SystemExit(1)
    try:
        increment = compute_increment(inventory, checked)
    except ValueError as error:
        print(json.dumps({"status": "invalid", "errors": [str(error)]}, ensure_ascii=False))
        raise SystemExit(1)
    write_json(args.out, increment)
    print(json.dumps({"status": "ok", "summary": increment["summary"], "increment_output": args.out}, ensure_ascii=False))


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


def command_check(args):
    inventory = read_json(args.inventory)
    increment = read_json(args.increment)
    result = read_json(args.result)
    errors = []
    warnings = []
    if inventory.get("inventory_verified") is not True:
        errors.append("inventory has not been explicitly verified against the input")
    if not isinstance(increment, dict) or not isinstance(increment.get("records"), list):
        errors.append("increment must contain a records array")
    else:
        relevance = [{"record_id": item.get("record_id"), "relevance": item.get("relevance"), "quote": (item.get("evidence") or {}).get("quote"), "rationale": "reconstructed from increment for re-verification"} for item in increment["records"] if isinstance(item, dict)]
        relevance_errors, checked = validate_relevance(inventory, relevance)
        errors.extend(f"increment relevance: {message}" for message in relevance_errors)
        if not relevance_errors:
            try:
                recomputed = compute_increment(inventory, checked)
                if recomputed != increment:
                    errors.append("increment does not match recomputation from the inventory (dispositions, alerts, snapshot or summary were altered)")
            except ValueError as error:
                errors.append(f"increment continuity: {error}")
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
        for record in inventory["records"]:
            if record["record_id"] not in result_strings:
                errors.append(f"result.json has no traceable record_id {record['record_id']}")
        if "records" in result:
            entries = result["records"]
            if not isinstance(entries, list):
                errors.append("result.records must be an array")
            else:
                if len(entries) != inventory["record_count"]:
                    errors.append(f"result.records covers {len(entries)} of {inventory['record_count']} fetched records")
                increment_by_id = {item["record_id"]: item for item in increment.get("records", []) if isinstance(item, dict)}
                for entry in entries:
                    if not isinstance(entry, dict):
                        errors.append("result.records entry is not an object")
                        continue
                    rid = clean_text(entry.get("record_id"))
                    if rid not in increment_by_id:
                        errors.append(f"result.records contains unknown record {rid!r}")
                        continue
                    if "disposition" in entry and entry["disposition"] != increment_by_id[rid]["disposition"]:
                        errors.append(f"result disposition mismatch for {rid}")
        else:
            warnings.append("result has no standard records array; per-record dispositions need manual verification")
        if "new_snapshot" in result and isinstance(increment, dict) and result["new_snapshot"] != increment.get("new_snapshot"):
            errors.append("result.new_snapshot differs from the validated increment snapshot")
    status = "invalid" if errors else "checked_with_warnings" if warnings else "checked"
    print(json.dumps({"status": status, "errors": errors[:60], "error_count": len(errors), "warnings": warnings}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Replayable incremental literature tracking with alert suppression")
    subparsers = parser.add_subparsers(dest="command", required=True)
    extract = subparsers.add_parser("extract")
    extract.add_argument("--case", required=True)
    extract.add_argument("--out", required=True)
    extract.add_argument("--records-path")
    extract.set_defaults(func=command_extract)
    diff = subparsers.add_parser("diff")
    diff.add_argument("--inventory", required=True)
    diff.add_argument("--relevance", required=True)
    diff.add_argument("--out", required=True)
    diff.set_defaults(func=command_diff)
    check = subparsers.add_parser("check")
    check.add_argument("--inventory", required=True)
    check.add_argument("--increment", required=True)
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
