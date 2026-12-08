#!/usr/bin/env python3
"""Search coverage and gap analysis against a frozen reference set.

Mechanically verifies every claimed hit, attributes every miss to a concrete
query/field/window/source, and measures the marginal gain of supplemental runs.
Python 3.9+ standard library only. Subcommands: extract -> assess -> check.
"""
import argparse
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

STATUSES = {"hit", "miss", "excluded"}
METHODS = {"doi_exact", "title_author_year", "manual"}
MISS_CATEGORIES = {"synonym_gap", "field_restriction", "time_window", "source_not_indexed", "identifier_anomaly", "other"}
ASPECTS = {"query", "fields", "time_window", "source", "reference"}
PHASES = {"baseline", "supplement"}
REF_STATUSES = {"active", "retracted", "unavailable"}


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


def normalize_authors(value):
    names = []
    if isinstance(value, str):
        names = [part for part in re.split(r";|\band\b|&|、|，", value) if part.strip()]
    elif isinstance(value, list):
        for entry in value:
            if isinstance(entry, str):
                names.append(entry)
            elif isinstance(entry, dict):
                family = clean_text(entry.get("family") or entry.get("last"))
                given = clean_text(entry.get("given") or entry.get("first"))
                full = clean_text(entry.get("name"))
                names.append(full or " ".join(part for part in (given, family) if part))
    return [clean_text(name) for name in names if clean_text(name)]


def author_keys(value):
    return sorted(normalized_title(name) for name in normalize_authors(value) if normalized_title(name))


def normalize_year(value):
    match = re.search(r"(18|19|20)\d{2}", clean_text(value))
    return match.group(0) if match else ""


def first_value(record, keys):
    for key in keys:
        if key in record and clean_text(record[key]):
            return clean_text(record[key])
    return ""


def identity(raw):
    return {
        "doi_key": normalized_doi(first_value(raw, ("doi", "DOI"))),
        "title_key": normalized_title(first_value(raw, ("title", "paper_title", "name", "标题", "题名"))),
        "year": normalize_year(first_value(raw, ("year", "publication_year", "published_year", "年份"))),
        "author_keys": author_keys(raw.get("authors") or raw.get("author") or raw.get("作者")),
    }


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


def locate_list(case, leaf_names, hint, explicit, marker):
    if explicit:
        value = resolve_path(case, explicit)
        if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
            raise ValueError(f"{explicit} must identify an array of objects")
        return explicit, value
    choices = []
    for path, value in iter_nodes(case):
        if isinstance(value, list) and value and all(isinstance(item, dict) for item in value):
            if any(hint in path.casefold() for hint in leaf_names) and all(marker(item) for item in value):
                choices.append((len(value), len(path), path, value))
    if not choices:
        for path, value in iter_nodes(case):
            if isinstance(value, list) and not value and path.rsplit(".", 1)[-1] in leaf_names:
                return path, value
        raise ValueError(f"Cannot locate {hint}; rerun with the explicit JSON path option")
    _, _, path, value = max(choices, key=lambda item: (item[0], -item[1]))
    return path, value


def reference_hash(raw_refs):
    return hashlib.sha256(json.dumps(raw_refs, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def command_extract(args):
    case = read_json(args.case)
    if not isinstance(case, dict):
        raise ValueError("case must be a JSON object")
    ref_path, raw_refs = locate_list(case, {"reference_set", "references", "known_set", "reference"}, "reference set", args.ref_path, lambda item: any(key in item for key in ("ref_id", "inclusion_reason", "title", "doi")))
    runs_path, raw_runs = locate_list(case, {"search_runs", "runs", "queries", "searches"}, "search runs", args.runs_path, lambda item: any(key in item for key in ("run_id", "query", "source", "records", "results")))
    policy = case.get("denominator_policy") or {}
    policy = {"exclude_retracted": bool(policy.get("exclude_retracted", False)), "exclude_unavailable": bool(policy.get("exclude_unavailable", False))}
    reference = []
    issues = []
    seen_refs = set()
    for index, raw in enumerate(raw_refs):
        ref_id = clean_text(raw.get("ref_id") or raw.get("id")) or f"REF{index + 1:03d}"
        if ref_id in seen_refs:
            raise ValueError(f"duplicate reference id in input: {ref_id}")
        seen_refs.add(ref_id)
        status = clean_text(raw.get("status")) or "active"
        if status not in REF_STATUSES:
            raise ValueError(f"{ref_id}: status must be one of {sorted(REF_STATUSES)}")
        if not clean_text(raw.get("inclusion_reason")):
            issues.append(f"{ref_id}: inclusion_reason missing in the reference set; justify inclusion during assessment")
        ident = identity(raw)
        if not ident["doi_key"] and len(ident["title_key"]) < 12:
            issues.append(f"{ref_id}: neither DOI nor a >=12-char normalized title; matching will need manual adjudication")
        reference.append({"ref_id": ref_id, "source_path": f"{ref_path}[{index}]", "raw": raw, "status": status, **ident})
    runs = []
    seen_runs = set()
    for index, raw in enumerate(raw_runs):
        run_id = clean_text(raw.get("run_id") or raw.get("id")) or f"Q{index + 1:03d}"
        if run_id in seen_runs:
            raise ValueError(f"duplicate run id in input: {run_id}")
        seen_runs.add(run_id)
        phase = clean_text(raw.get("phase")) or "baseline"
        if phase not in PHASES:
            raise ValueError(f"{run_id}: phase must be baseline or supplement")
        window = raw.get("time_window")
        if window is not None:
            if not isinstance(window, dict) or not isinstance(window.get("start"), int) or not isinstance(window.get("end"), int) or window["start"] > window["end"]:
                raise ValueError(f"{run_id}: time_window must be integer years with start <= end")
        records = []
        raw_records = raw.get("records") or raw.get("results") or []
        if not isinstance(raw_records, list):
            raise ValueError(f"{run_id}: records must be an array")
        for rindex, record in enumerate(raw_records):
            if not isinstance(record, dict):
                raise ValueError(f"{run_id}: record #{rindex + 1} is not an object")
            records.append({"record_id": f"{run_id}#{rindex + 1:03d}", "source_path": f"{runs_path}[{index}].records[{rindex}]", "raw": record, **identity(record)})
        runs.append({
            "run_id": run_id, "phase": phase, "source": clean_text(raw.get("source") or raw.get("database")),
            "query": raw.get("query", ""), "fields": raw.get("fields", []), "time_window": window,
            "source_path": f"{runs_path}[{index}]", "record_count": len(records), "records": records,
        })
    case_id = clean_text(case.get("case_id")) or clean_text(case.get("id"))
    inventory = {
        "case_id": case_id,
        "reference_source_path": ref_path,
        "runs_source_path": runs_path,
        "paths_are_explicit": bool(args.ref_path or args.runs_path),
        "inventory_verified": False,
        "output_contract": case.get("output_contract"),
        "denominator_policy": policy,
        "reference_hash": reference_hash(raw_refs),
        "reference_count": len(reference),
        "reference": reference,
        "reference_issues": issues,
        "runs": runs,
    }
    template = [{"ref_id": item["ref_id"], "status": "unreviewed", "matched": None, "miss": None, "exclusion_reason": ""} for item in reference]
    write_json(args.out + "/inventory.json", inventory)
    write_json(args.out + "/hitmatrix.template.json", template)
    print(json.dumps({"status": "extracted", "requires_inventory_verification": True, "case_id": case_id, "reference_count": len(reference), "run_count": len(runs), "reference_hash": inventory["reference_hash"], "reference_issues": issues, "inventory": args.out + "/inventory.json", "hitmatrix_template": args.out + "/hitmatrix.template.json"}, ensure_ascii=False))


def run_haystack(run, aspect):
    if aspect == "query":
        return [clean_text(run["query"]) if isinstance(run["query"], str) else json.dumps(run["query"], ensure_ascii=False)]
    if aspect == "fields":
        return [" ".join(clean_text(f) for f in run["fields"]), json.dumps(run["fields"], ensure_ascii=False)]
    if aspect == "time_window":
        return [json.dumps(run["time_window"], ensure_ascii=False)] if run["time_window"] is not None else []
    if aspect == "source":
        return [run["source"]]
    return []


def identifier_match(ref, record):
    if ref["doi_key"] and ref["doi_key"] == record["doi_key"]:
        return "doi_exact"
    if len(ref["title_key"]) >= 12 and ref["title_key"] == record["title_key"] and ref["year"] and ref["year"] == record["year"] and set(ref["author_keys"]) & set(record["author_keys"]):
        return "title_author_year"
    return None


def validate_hits(inventory, hits):
    errors = []
    refs = {item["ref_id"]: item for item in inventory["reference"]}
    runs = {item["run_id"]: item for item in inventory["runs"]}
    records = {record["record_id"]: (run, record) for run in inventory["runs"] for record in run["records"]}
    if not isinstance(hits, dict):
        return ["hits must be a JSON object with entries and stop_rule"], {}
    entries = hits.get("entries")
    if not isinstance(entries, list):
        return ["hits.entries must be a JSON array"], {}
    seen = set()
    checked = {}
    for position, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            errors.append(f"entry #{position}: not an object")
            continue
        ref_id = clean_text(entry.get("ref_id"))
        if ref_id not in refs:
            errors.append(f"entry #{position}: unknown ref_id {ref_id!r}")
            continue
        if ref_id in seen:
            errors.append(f"{ref_id}: duplicate entry")
            continue
        seen.add(ref_id)
        ref = refs[ref_id]
        status = entry.get("status")
        if status not in STATUSES:
            errors.append(f"{ref_id}: status must be one of {sorted(STATUSES)} (template 'unreviewed' must be replaced)")
            continue
        if status == "excluded":
            policy = inventory["denominator_policy"]
            allowed = (ref["status"] == "retracted" and policy["exclude_retracted"]) or (ref["status"] == "unavailable" and policy["exclude_unavailable"])
            if not allowed:
                errors.append(f"{ref_id}: exclusion not allowed by denominator_policy for status {ref['status']!r}")
            if not clean_text(entry.get("exclusion_reason")):
                errors.append(f"{ref_id}: exclusion_reason required")
        elif status == "hit":
            matched = entry.get("matched")
            if not isinstance(matched, dict) or matched.get("record_id") not in records:
                errors.append(f"{ref_id}: hit requires a locatable matched record pointer")
                continue
            run, record = records[matched["record_id"]]
            if matched.get("run_id") != run["run_id"]:
                errors.append(f"{ref_id}: matched run_id does not own the matched record")
            method = matched.get("method")
            if method not in METHODS:
                errors.append(f"{ref_id}: invalid match method {method!r}")
                continue
            if method == "doi_exact":
                if not ref["doi_key"] or ref["doi_key"] != record["doi_key"]:
                    errors.append(f"{ref_id}: claimed doi_exact hit does not verify against the matched record DOI")
            elif method == "title_author_year":
                if identifier_match(ref, record) != "title_author_year":
                    errors.append(f"{ref_id}: claimed title_author_year hit does not verify (title/year/authors)")
            else:
                proofs = matched.get("evidence")
                if not clean_text(matched.get("notes")) or not isinstance(proofs, list):
                    errors.append(f"{ref_id}: manual hit requires notes and evidence from both sides")
                    continue
                sides = {}
                for proof in proofs:
                    if not isinstance(proof, dict) or proof.get("side") not in {"reference", "record"}:
                        errors.append(f"{ref_id}: manual evidence needs side=reference|record")
                        continue
                    quote = proof.get("quote")
                    haystack = scalar_strings(ref["raw"]) if proof["side"] == "reference" else scalar_strings(record["raw"])
                    if not isinstance(quote, str) or not quote.strip() or not any(quote in text for text in haystack):
                        errors.append(f"{ref_id}: manual evidence quote not found verbatim on the {proof['side']} side")
                    sides[proof["side"]] = True
                if set(sides) != {"reference", "record"}:
                    errors.append(f"{ref_id}: manual hit needs verbatim evidence from both reference and record")
        else:
            miss = entry.get("miss")
            if not isinstance(miss, dict):
                errors.append(f"{ref_id}: miss requires an attribution object")
                continue
            category = miss.get("category")
            if category not in MISS_CATEGORIES:
                errors.append(f"{ref_id}: invalid miss category {category!r}")
            examined = miss.get("examined_runs")
            if not isinstance(examined, list) or not examined or any(run_id not in runs for run_id in examined):
                errors.append(f"{ref_id}: examined_runs must be a non-empty list of known run ids")
                examined = []
            if not clean_text(miss.get("explanation")):
                errors.append(f"{ref_id}: miss explanation required")
            proofs = miss.get("evidence")
            if not isinstance(proofs, list) or not proofs:
                errors.append(f"{ref_id}: miss requires verbatim evidence pointing at the responsible query/field/window/source")
                proofs = []
            for proof in proofs:
                if not isinstance(proof, dict):
                    errors.append(f"{ref_id}: miss evidence not an object")
                    continue
                aspect = proof.get("aspect")
                quote = proof.get("quote")
                if aspect not in ASPECTS:
                    errors.append(f"{ref_id}: invalid evidence aspect {aspect!r}")
                    continue
                if aspect == "reference":
                    haystack = scalar_strings(ref["raw"])
                else:
                    run_id = proof.get("run_id")
                    if run_id not in runs:
                        errors.append(f"{ref_id}: evidence run_id {run_id!r} unknown")
                        continue
                    if run_id not in examined:
                        errors.append(f"{ref_id}: evidence run {run_id} is not in examined_runs")
                    haystack = run_haystack(runs[run_id], aspect)
                if not isinstance(quote, str) or not quote.strip() or not any(quote in text for text in haystack):
                    errors.append(f"{ref_id}: miss evidence quote not found verbatim in aspect {aspect!r}")
            if category == "time_window" and examined:
                windows = [runs[run_id]["time_window"] for run_id in examined if runs[run_id]["time_window"] is not None]
                if not windows:
                    errors.append(f"{ref_id}: time_window attribution requires an examined run with a declared time_window")
                elif ref["year"] and all(window["start"] <= int(ref["year"]) <= window["end"] for window in windows):
                    errors.append(f"{ref_id}: time_window attribution contradicts the declared windows (reference year is inside every examined window)")
        checked[ref_id] = entry
    missing = sorted(set(refs) - seen)
    if missing:
        errors.append("reference items missing from hit matrix: " + ", ".join(missing))
    stop = hits.get("stop_rule")
    if not isinstance(stop, dict) or not clean_text(stop.get("reason")):
        errors.append("stop_rule.reason required (when and why supplemental searching stops)")
    elif not isinstance(stop.get("residual_miss_count"), int) or isinstance(stop.get("residual_miss_count"), bool) or stop["residual_miss_count"] != sum(item.get("status") == "miss" for item in checked.values()):
        errors.append("stop_rule.residual_miss_count must equal the actual number of misses")
    return errors, checked


def compute_coverage(inventory, checked):
    policy = inventory["denominator_policy"]
    excluded = [ref_id for ref_id, entry in sorted(checked.items()) if entry["status"] == "excluded"]
    eligible = [item for item in inventory["reference"] if item["ref_id"] not in excluded]
    hit_ids = sorted(ref_id for ref_id, entry in checked.items() if entry["status"] == "hit")
    miss_ids = sorted(ref_id for ref_id, entry in checked.items() if entry["status"] == "miss")
    rate = round(len(hit_ids) / len(eligible), 4) if eligible else None
    baseline_hits = set()
    for ref in inventory["reference"]:
        for run in inventory["runs"]:
            if run["phase"] != "baseline":
                continue
            if any(identifier_match(ref, record) for record in run["records"]):
                baseline_hits.add(ref["ref_id"])
                break
    supplement_runs = [run for run in inventory["runs"] if run["phase"] == "supplement"]
    new_hits = []
    per_run_gain = {}
    for run in supplement_runs:
        gain = []
        for ref_id in hit_ids:
            entry = checked[ref_id]
            matched = entry.get("matched") or {}
            if matched.get("run_id") == run["run_id"] and ref_id not in baseline_hits and ref_id not in new_hits:
                gain.append(ref_id)
        per_run_gain[run["run_id"]] = gain
        new_hits.extend(gain)
    no_gain_runs = sorted(run_id for run_id, gain in per_run_gain.items() if not gain)
    categories = {}
    for ref_id in miss_ids:
        category = checked[ref_id]["miss"]["category"]
        categories[category] = categories.get(category, 0) + 1
    uncertainty = list(inventory["reference_issues"])
    for ref_id in excluded:
        uncertainty.append(f"{ref_id}: excluded from the denominator ({checked[ref_id]['exclusion_reason']}); still listed, not deleted")
    if no_gain_runs:
        uncertainty.append(f"supplemental runs with zero marginal gain: {', '.join(no_gain_runs)}; they did not reduce misses and must not be reported as if they did")
    if not eligible:
        uncertainty.append("eligible denominator is zero; coverage_rate is null, not 1.0")
    if not inventory["runs"]:
        uncertainty.append("no search runs provided; every active reference item is a miss with no query evidence available")
    per_reference = []
    for ref in inventory["reference"]:
        entry = checked[ref["ref_id"]]
        per_reference.append({
            "ref_id": ref["ref_id"],
            "source_path": ref["source_path"],
            "reference_status": ref["status"],
            "status": entry["status"],
            "matched": entry.get("matched"),
            "miss": entry.get("miss"),
            "exclusion_reason": clean_text(entry.get("exclusion_reason")),
        })
    return {
        "case_id": inventory["case_id"],
        "status": "complete",
        "denominator": {"reference_total": len(inventory["reference"]), "excluded": len(excluded), "eligible": len(eligible), "policy": policy, "reference_hash": inventory["reference_hash"], "excluded_refs": excluded},
        "coverage": {"hit_count": len(hit_ids), "miss_count": len(miss_ids), "coverage_rate": rate, "miss_rate": round(len(miss_ids) / len(eligible), 4) if eligible else None},
        "per_reference": per_reference,
        "miss_categories": dict(sorted(categories.items())),
        "supplement": {"supplement_runs": [run["run_id"] for run in supplement_runs], "new_hits": sorted(new_hits), "per_run_gain": dict(sorted(per_run_gain.items())), "no_gain_runs": no_gain_runs},
        "stop_rule": {"reason": clean_text(inventory.get("_stop_reason", "")), "residual_miss_count": len(miss_ids)},
        "uncertainty": uncertainty,
    }


def command_assess(args):
    inventory = read_json(args.inventory)
    if inventory.get("inventory_verified") is not True:
        print(json.dumps({"status": "invalid", "errors": ["inventory_verified must be true after comparing the frozen reference set and every run with the input"]}, ensure_ascii=False))
        raise SystemExit(1)
    hits = read_json(args.hits)
    errors, checked = validate_hits(inventory, hits)
    if errors:
        print(json.dumps({"status": "invalid", "error_count": len(errors), "errors": errors[:40]}, ensure_ascii=False, indent=2))
        raise SystemExit(1)
    inventory["_stop_reason"] = clean_text(hits["stop_rule"]["reason"])
    coverage = compute_coverage(inventory, checked)
    write_json(args.out, coverage)
    print(json.dumps({"status": "ok", "denominator": coverage["denominator"], "coverage": coverage["coverage"], "supplement": coverage["supplement"], "coverage_output": args.out}, ensure_ascii=False))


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
    coverage = read_json(args.coverage)
    result = read_json(args.result)
    errors = []
    warnings = []
    if inventory.get("inventory_verified") is not True:
        errors.append("inventory has not been explicitly verified against the input")
    if not isinstance(coverage, dict) or not isinstance(coverage.get("per_reference"), list):
        errors.append("coverage must contain a per_reference array")
    else:
        if coverage.get("denominator", {}).get("reference_hash") != inventory.get("reference_hash"):
            errors.append("reference set hash differs from the frozen inventory hash")
        hits = {"entries": [{"ref_id": item.get("ref_id"), "status": item.get("status"), "matched": item.get("matched"), "miss": item.get("miss"), "exclusion_reason": item.get("exclusion_reason", "")} for item in coverage["per_reference"] if isinstance(item, dict)], "stop_rule": coverage.get("stop_rule", {})}
        hit_errors, checked = validate_hits(inventory, hits)
        errors.extend(f"coverage per_reference: {message}" for message in hit_errors)
        if not hit_errors:
            inventory["_stop_reason"] = clean_text(coverage.get("stop_rule", {}).get("reason"))
            recomputed = compute_coverage(inventory, checked)
            if recomputed != coverage:
                errors.append("coverage does not match recomputation from the inventory (rates, attribution, supplement gain or denominator were altered)")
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
        for ref in inventory["reference"]:
            if ref["ref_id"] not in result_strings:
                errors.append(f"result.json has no traceable ref_id {ref['ref_id']}")
        if "per_reference" in result:
            entries = result["per_reference"]
            if not isinstance(entries, list):
                errors.append("result.per_reference must be an array")
            else:
                if len(entries) != inventory["reference_count"]:
                    errors.append(f"result.per_reference covers {len(entries)} of {inventory['reference_count']} reference items")
                coverage_by_id = {item["ref_id"]: item for item in coverage.get("per_reference", []) if isinstance(item, dict)}
                for entry in entries:
                    if not isinstance(entry, dict):
                        errors.append("result.per_reference entry is not an object")
                        continue
                    ref_id = clean_text(entry.get("ref_id"))
                    if ref_id not in coverage_by_id:
                        errors.append(f"result.per_reference contains unknown reference {ref_id!r}")
                        continue
                    if "status" in entry and entry["status"] != coverage_by_id[ref_id]["status"]:
                        errors.append(f"result status mismatch for {ref_id}")
        else:
            warnings.append("result has no standard per_reference array; per-item hit/miss semantics need manual verification")
        if "coverage" in result and isinstance(coverage, dict) and result["coverage"] != coverage.get("coverage"):
            errors.append("result.coverage differs from the validated recomputation")
        if "denominator" in result and isinstance(coverage, dict) and result["denominator"] != coverage.get("denominator"):
            errors.append("result.denominator differs from the frozen reference denominator")
    status = "invalid" if errors else "checked_with_warnings" if warnings else "checked"
    print(json.dumps({"status": status, "errors": errors[:60], "error_count": len(errors), "warnings": warnings}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Reference-set coverage measurement, miss attribution and supplemental-gain audit")
    subparsers = parser.add_subparsers(dest="command", required=True)
    extract = subparsers.add_parser("extract")
    extract.add_argument("--case", required=True)
    extract.add_argument("--out", required=True)
    extract.add_argument("--ref-path")
    extract.add_argument("--runs-path")
    extract.set_defaults(func=command_extract)
    assess = subparsers.add_parser("assess")
    assess.add_argument("--inventory", required=True)
    assess.add_argument("--hits", required=True)
    assess.add_argument("--out", required=True)
    assess.set_defaults(func=command_assess)
    check = subparsers.add_parser("check")
    check.add_argument("--inventory", required=True)
    check.add_argument("--coverage", required=True)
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
