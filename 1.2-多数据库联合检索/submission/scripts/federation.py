#!/usr/bin/env python3
"""Multi-database union search: normalize, deduplicate, merge with field provenance.

Python 3.9+ standard library only. Deterministic, offline.
Subcommands: extract -> merge -> check.
"""
import argparse
import hashlib
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

FIELD_KEYS = {
    "title": ("title", "title_en", "paper_title", "name", "标题", "题名"),
    "authors": ("authors", "author", "creators", "作者"),
    "year": ("year", "publication_year", "published_year", "pub_year", "年份"),
    "venue": ("venue", "journal", "container_title", "container-title", "publication", "source_title", "期刊"),
    "doi": ("doi", "DOI", "article_doi"),
    "type": ("type", "publication_type", "genre", "document_type", "文献类型"),
    "url": ("url", "link", "landing_page"),
}
IDENTITY_FIELDS = ("title", "authors", "year", "venue", "doi", "type")
MERGE_FIELDS = IDENTITY_FIELDS + ("url",)
BASES = {"single_record", "doi_exact", "title_author_year", "manual"}
RESOLUTION_RULES = {"source_priority", "manual"}
OK_STATUSES = {"ok", "success", "completed"}


def read_json(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=False)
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
                family = clean_text(entry.get("family") or entry.get("last") or entry.get("surname"))
                given = clean_text(entry.get("given") or entry.get("first"))
                full = clean_text(entry.get("name") or entry.get("full_name"))
                names.append(full or " ".join(part for part in (given, family) if part))
    return [clean_text(name) for name in names if clean_text(name)]


def author_keys(names):
    return sorted(normalized_title(name) for name in names if normalized_title(name))


def normalize_year(value):
    text = clean_text(value)
    match = re.search(r"(18|19|20)\d{2}", text)
    return match.group(0) if match else ""


def raw_field(record, field):
    for key in FIELD_KEYS[field]:
        if key in record:
            value = record[key]
            if isinstance(value, (str, int, float, list)) and clean_text(value) or isinstance(value, list) and value:
                return key, value
    return "", None


def normalized_fields(record):
    norm = {}
    for field in MERGE_FIELDS:
        _, value = raw_field(record, field)
        if field == "authors":
            norm["authors"] = normalize_authors(value)
        elif field == "year":
            norm["year"] = normalize_year(value)
        elif field == "doi":
            norm["doi"] = clean_text(value)
            norm["doi_key"] = normalized_doi(value)
        elif field == "title":
            norm["title"] = clean_text(value)
            norm["title_key"] = normalized_title(value)
        else:
            norm[field] = clean_text(value)
    return norm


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


def db_records(db):
    for key in ("records", "results", "items", "papers", "response"):
        value = db.get(key)
        if isinstance(value, list):
            return key, value
    return "", []


def locate_databases(case):
    choices = []
    for path, value in iter_nodes(case):
        if isinstance(value, list) and value and all(isinstance(item, dict) for item in value):
            if all(("name" in item or "database" in item or "source" in item) and any(k in item for k in ("records", "results", "items", "papers", "response")) for item in value):
                choices.append((len(value), len(path), path, value))
    if not choices:
        for path, value in iter_nodes(case):
            if isinstance(value, list) and not value and path.rsplit(".", 1)[-1] in {"databases", "sources"}:
                return path, value
        raise ValueError("Cannot locate database responses; rerun with --db-path JSON path")
    _, _, path, value = max(choices, key=lambda item: (item[0], -item[1]))
    return path, value


def db_name(db, index):
    return clean_text(db.get("name") or db.get("database") or db.get("source")) or f"db-{index + 1:02d}"


def command_extract(args):
    case = read_json(args.case)
    if args.db_path:
        databases = resolve_path(case, args.db_path)
        if not isinstance(databases, list) or not all(isinstance(item, dict) for item in databases):
            raise ValueError("--db-path must identify an array of database objects")
        source_path = args.db_path
    else:
        source_path, databases = locate_databases(case)
    used_names = set()
    db_entries = []
    records = []
    for db_index, db in enumerate(databases):
        name = db_name(db, db_index)
        if name in used_names:
            raise ValueError(f"duplicate database name in input: {name}")
        used_names.add(name)
        key, raw_records = db_records(db)
        db_path = f"{source_path}[{db_index}]"
        db_entries.append({
            "name": name,
            "status": clean_text(db.get("status")) or ("ok" if raw_records or key else "unknown"),
            "query": db.get("query") if db.get("query") is not None else "",
            "record_count": len(raw_records),
            "source_path": db_path,
            "records_key": key,
        })
        for index, raw in enumerate(raw_records):
            if not isinstance(raw, dict):
                raise ValueError(f"{db_path}.{key}[{index}] is not an object")
            norm = normalized_fields(raw)
            record_id = f"{name}#{index + 1:03d}"
            records.append({
                "record_id": record_id,
                "db": name,
                "input_index": index + 1,
                "source_path": f"{db_path}.{key}[{index}]" if key else f"{db_path}[{index}]",
                "raw": raw,
                "norm": norm,
                "missing": [field for field in MERGE_FIELDS if not norm.get(field) and not (field == "doi" and norm.get("doi_key"))],
            })
    groups = suggest_groups(records)
    case_id = clean_text(case.get("case_id")) or clean_text(case.get("id")) if isinstance(case, dict) else ""
    inventory = {
        "case_id": case_id,
        "db_source_path": source_path,
        "db_path_is_explicit": bool(args.db_path),
        "inventory_verified": False,
        "output_contract": case.get("output_contract") if isinstance(case, dict) else None,
        "databases": db_entries,
        "record_count": len(records),
        "records": records,
        "suggested_duplicate_groups": groups,
    }
    template = {
        "field_priority": [entry["name"] for entry in db_entries],
        "clusters": [{"cluster_id": f"C{index + 1:03d}", "members": [item["record_id"]], "basis": "single_record", "evidence": [], "notes": ""} for index, item in enumerate(records)],
        "conflict_resolutions": [],
    }
    write_json(args.out + "/inventory.json", inventory)
    write_json(args.out + "/merge.template.json", template)
    print(json.dumps({"status": "extracted", "requires_inventory_verification": True, "case_id": case_id, "db_source_path": source_path, "database_count": len(db_entries), "record_count": len(records), "suggested_duplicate_groups": len(groups), "inventory": args.out + "/inventory.json", "merge_template": args.out + "/merge.template.json"}, ensure_ascii=False))


def suggest_groups(records):
    parents = {item["record_id"]: item["record_id"] for item in records}

    def find(rid):
        while parents[rid] != rid:
            parents[rid] = parents[parents[rid]]
            rid = parents[rid]
        return rid

    def union(left, right):
        left, right = find(left), find(right)
        if left != right:
            parents[right] = left

    dois = defaultdict(list)
    titles = defaultdict(list)
    for item in records:
        if item["norm"]["doi_key"]:
            dois[item["norm"]["doi_key"]].append(item["record_id"])
        if len(item["norm"]["title_key"]) >= 12:
            titles[item["norm"]["title_key"]].append(item["record_id"])
    for values in list(dois.values()) + list(titles.values()):
        for rid in values[1:]:
            union(values[0], rid)
    groups = defaultdict(list)
    for item in records:
        groups[find(item["record_id"])].append(item["record_id"])
    return sorted((sorted(v) for v in groups.values() if len(v) > 1), key=lambda v: v[0])


def field_values(members, field):
    """Return [(record, raw_value)] for members with a non-empty field."""
    found = []
    for record in members:
        key, value = raw_field(record["raw"], field)
        if field == "authors":
            if normalize_authors(value):
                found.append((record, value))
        elif clean_text(value):
            found.append((record, value))
    return found


def field_signature(record, field):
    norm = record["norm"]
    if field == "title":
        return norm["title_key"]
    if field == "authors":
        return tuple(author_keys(norm["authors"]))
    if field == "year":
        return norm["year"]
    if field == "doi":
        return norm["doi_key"]
    return clean_text(norm.get(field)).casefold()


def cluster_conflicts(members):
    conflicts = {}
    for field in IDENTITY_FIELDS:
        signatures = {field_signature(record, field) for record in members if field_signature(record, field)}
        if len(signatures) > 1:
            conflicts[field] = sorted({clean_text(value) if field != "authors" else json.dumps(normalize_authors(value), ensure_ascii=False) for record, value in field_values(members, field)})
    return conflicts


def validate_decisions(inventory, decisions):
    errors = []
    by_id = {item["record_id"]: item for item in inventory["records"]}
    db_names = [entry["name"] for entry in inventory["databases"]]
    if not isinstance(decisions, dict):
        return ["decisions must be a JSON object"], {}
    priority = decisions.get("field_priority")
    if not isinstance(priority, list) or sorted(priority) != sorted(db_names):
        return [f"field_priority must be a permutation of the input database names {db_names}"], {}
    clusters = decisions.get("clusters")
    if not isinstance(clusters, list):
        return ["clusters must be a JSON array"], {}
    resolutions = decisions.get("conflict_resolutions", [])
    if not isinstance(resolutions, list):
        return ["conflict_resolutions must be a JSON array"], {}
    seen_records = {}
    seen_clusters = set()
    checked = {}
    for position, cluster in enumerate(clusters, 1):
        if not isinstance(cluster, dict):
            errors.append(f"cluster #{position}: not an object")
            continue
        cid = clean_text(cluster.get("cluster_id"))
        if not cid or cid in seen_clusters:
            errors.append(f"cluster #{position}: missing or duplicate cluster_id")
            continue
        seen_clusters.add(cid)
        members = cluster.get("members")
        if not isinstance(members, list) or not members:
            errors.append(f"{cid}: members must be a non-empty array")
            continue
        member_records = []
        valid = True
        for rid in members:
            if rid not in by_id:
                errors.append(f"{cid}: unknown member record_id {rid!r}")
                valid = False
            elif rid in seen_records:
                errors.append(f"{cid}: record {rid} already assigned to cluster {seen_records[rid]}")
                valid = False
            else:
                seen_records[rid] = cid
                member_records.append(by_id[rid])
        if not valid:
            continue
        basis = cluster.get("basis")
        if basis not in BASES:
            errors.append(f"{cid}: invalid basis {basis!r}")
            continue
        if basis == "single_record" and len(members) != 1:
            errors.append(f"{cid}: single_record basis requires exactly one member")
        if basis == "doi_exact":
            keys = {record["norm"]["doi_key"] for record in member_records}
            if len(members) < 2 or "" in keys or len(keys) != 1:
                errors.append(f"{cid}: doi_exact requires >=2 members sharing one non-empty normalized DOI")
        if basis == "title_author_year":
            titles = {record["norm"]["title_key"] for record in member_records}
            years = {record["norm"]["year"] for record in member_records}
            author_sets = [set(author_keys(record["norm"]["authors"])) for record in member_records]
            shared = set.intersection(*author_sets) if author_sets else set()
            if len(members) < 2 or len(titles) != 1 or len(next(iter(titles))) < 12 or "" in years or len(years) != 1 or not shared:
                errors.append(f"{cid}: title_author_year requires identical normalized title (>=12 chars), identical non-empty year and >=1 shared author")
        evidence = cluster.get("evidence", [])
        if basis == "manual" and (len(members) < 2 or not clean_text(cluster.get("notes")) or not evidence):
            errors.append(f"{cid}: manual merge of >=2 records requires notes and verbatim evidence")
        for proof in evidence if isinstance(evidence, list) else []:
            if not isinstance(proof, dict) or proof.get("record_id") not in by_id:
                errors.append(f"{cid}: evidence must reference a known record_id")
                continue
            record = by_id[proof["record_id"]]
            quote = proof.get("quote")
            field = proof.get("field")
            if proof.get("record_id") not in members:
                errors.append(f"{cid}: evidence record {proof['record_id']} is outside the cluster")
            if not isinstance(quote, str) or not quote.strip():
                errors.append(f"{cid}: empty evidence quote")
                continue
            haystacks = [clean_text(v) for v in scalar_strings(record["raw"])]
            if not any(quote in text for text in haystacks):
                errors.append(f"{cid}: quote not found verbatim in record {proof['record_id']}")
        checked[cid] = {"cluster": cluster, "members": member_records, "conflicts": cluster_conflicts(member_records)}
    missing = sorted(set(by_id) - set(seen_records))
    if missing:
        errors.append("records missing from clusters: " + ", ".join(missing))
    resolution_index = {}
    for position, resolution in enumerate(resolutions, 1):
        if not isinstance(resolution, dict):
            errors.append(f"conflict_resolution #{position}: not an object")
            continue
        cid = clean_text(resolution.get("cluster_id"))
        field = resolution.get("field")
        if cid not in checked:
            errors.append(f"conflict_resolution #{position}: unknown cluster_id {cid!r}")
            continue
        if field not in IDENTITY_FIELDS:
            errors.append(f"conflict_resolution #{position}: invalid field {field!r}")
            continue
        key = (cid, field)
        if key in resolution_index:
            errors.append(f"{cid}: duplicate resolution for field {field}")
            continue
        resolution_index[key] = resolution
        if field not in checked[cid]["conflicts"]:
            errors.append(f"{cid}: resolution declared for field {field} without an actual conflict")
            continue
        chosen = resolution.get("chosen_value")
        allowed = checked[cid]["conflicts"][field]
        chosen_text = json.dumps(normalize_authors(chosen), ensure_ascii=False) if field == "authors" and isinstance(chosen, list) else clean_text(chosen)
        if chosen_text not in allowed:
            errors.append(f"{cid}: chosen_value for {field} is not an actual member value")
            continue
        rule = resolution.get("rule")
        if rule not in RESOLUTION_RULES:
            errors.append(f"{cid}: invalid resolution rule {rule!r}")
            continue
        if rule == "manual" and not clean_text(resolution.get("rationale")):
            errors.append(f"{cid}: manual resolution requires rationale")
        if rule == "source_priority":
            providers = field_values(checked[cid]["members"], field)
            providers.sort(key=lambda pair: priority.index(pair[0]["db"]))
            expected = providers[0][1]
            expected_text = json.dumps(normalize_authors(expected), ensure_ascii=False) if field == "authors" else clean_text(expected)
            if chosen_text != expected_text:
                errors.append(f"{cid}: source_priority resolution for {field} must take the value from {providers[0][0]['db']}")
    for cid, info in checked.items():
        for field in info["conflicts"]:
            if (cid, field) not in resolution_index:
                errors.append(f"{cid}: unresolved conflict for field {field}")
    return errors, {"checked": checked, "priority": priority, "resolutions": resolution_index}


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


def merge_cluster(cid, info, priority, resolutions):
    cluster = info["cluster"]
    members = info["members"]
    fields = {}
    for field in MERGE_FIELDS:
        providers = field_values(members, field)
        providers.sort(key=lambda pair: (priority.index(pair[0]["db"]), pair[0]["input_index"]))
        resolution = resolutions.get((cid, field))
        if resolution is not None:
            chosen_text = json.dumps(normalize_authors(resolution.get("chosen_value")), ensure_ascii=False) if field == "authors" and isinstance(resolution.get("chosen_value"), list) else clean_text(resolution.get("chosen_value"))
            match = next(((record, value) for record, value in providers if (json.dumps(normalize_authors(value), ensure_ascii=False) if field == "authors" else clean_text(value)) == chosen_text), None)
            record, value = match if match else providers[0]
        elif providers:
            record, value = providers[0]
        else:
            record, value = None, None
        if record is None:
            fields[field] = {"value": [] if field == "authors" else None, "status": "missing", "provenance": None}
        else:
            raw_key, _ = raw_field(record["raw"], field)
            merged_value = normalize_authors(value) if field == "authors" else (normalize_year(value) if field == "year" else clean_text(value))
            fields[field] = {
                "value": merged_value,
                "status": "filled",
                "provenance": {"record_id": record["record_id"], "db": record["db"], "source_path": record["source_path"], "raw_key": raw_key},
            }
    conflicts_resolved = []
    for field in sorted(info["conflicts"]):
        resolution = resolutions[(cid, field)]
        conflicts_resolved.append({"field": field, "candidate_values": info["conflicts"][field], "chosen_value": resolution.get("chosen_value"), "rule": resolution.get("rule"), "rationale": clean_text(resolution.get("rationale"))})
    dbs = sorted({record["db"] for record in members})
    return {
        "cluster_id": cid,
        "members": [record["record_id"] for record in sorted(members, key=lambda r: (priority.index(r["db"]), r["input_index"]))],
        "member_databases": dbs,
        "basis": cluster["basis"],
        "notes": clean_text(cluster.get("notes")),
        "single_source": len(dbs) == 1,
        "fields": fields,
        "conflicts_resolved": conflicts_resolved,
        "title_key": next((record["norm"]["title_key"] for record in members if record["norm"]["title_key"]), ""),
    }


def coverage_report(inventory, merged_records):
    per_db = []
    for entry in inventory["databases"]:
        fields_present = sorted({field for record in inventory["records"] if record["db"] == entry["name"] for field in MERGE_FIELDS if record["norm"].get(field) or (field == "doi" and record["norm"]["doi_key"])})
        per_db.append({"name": entry["name"], "status": entry["status"], "query": entry["query"], "record_count": entry["record_count"], "fields_present": fields_present})
    field_coverage = {}
    for field in MERGE_FIELDS:
        entries = [(item.get("fields") or {}).get(field) or {} for item in merged_records]
        filled = [item.get("cluster_id") for item, entry in zip(merged_records, entries) if entry.get("status") == "filled"]
        field_coverage[field] = {
            "clusters_filled": len(filled),
            "clusters_missing": len(merged_records) - len(filled),
            "dbs_providing": sorted({entry["provenance"]["db"] for entry in entries if isinstance(entry.get("provenance"), dict) and entry["provenance"].get("db")}),
        }
    failed = [entry for entry in inventory["databases"] if entry["status"].casefold() not in OK_STATUSES]
    gaps = [f"database {entry['name']} status={entry['status']}: query {json.dumps(entry['query'], ensure_ascii=False)} did not complete; its coverage is a known gap" for entry in failed]
    multi_db = len(inventory["databases"]) > 1
    single_source = [item.get("cluster_id") for item in merged_records if multi_db and item.get("single_source")]
    return {
        "per_db": per_db,
        "field_coverage": field_coverage,
        "single_source_clusters": single_source,
        "failed_databases": [{"name": entry["name"], "status": entry["status"], "query": entry["query"]} for entry in failed],
        "gaps": gaps,
    }


def command_merge(args):
    inventory = read_json(args.inventory)
    if inventory.get("inventory_verified") is not True:
        print(json.dumps({"status": "invalid", "errors": ["inventory_verified must be true after comparing every database, query and raw record with the input"]}, ensure_ascii=False))
        raise SystemExit(1)
    decisions = read_json(args.decisions)
    errors, context = validate_decisions(inventory, decisions)
    if errors:
        print(json.dumps({"status": "invalid", "error_count": len(errors), "errors": errors[:40]}, ensure_ascii=False, indent=2))
        raise SystemExit(1)
    merged_records = [merge_cluster(cid, info, context["priority"], context["resolutions"]) for cid, info in sorted(context["checked"].items())]
    merged_records.sort(key=lambda item: (item["title_key"], item["cluster_id"]))
    coverage = coverage_report(inventory, merged_records)
    duplicate_records = sum(len(item["members"]) - 1 for item in merged_records)
    conflict_count = sum(len(item["conflicts_resolved"]) for item in merged_records)
    uncertainty = list(coverage["gaps"])
    for item in merged_records:
        missing = [field for field in MERGE_FIELDS if item["fields"][field]["status"] == "missing"]
        if missing:
            uncertainty.append(f"{item['cluster_id']}: fields missing in every source: {', '.join(missing)}")
    result = {
        "case_id": inventory["case_id"],
        "status": "complete",
        "summary": {"input_records": inventory["record_count"], "cluster_count": len(merged_records), "duplicate_records_merged": duplicate_records, "conflicts_resolved": conflict_count},
        "field_priority": context["priority"],
        "merge_policy": "identity fields require explicit conflict resolution; values taken from highest-priority database unless manually resolved; url merged by priority without conflict gate; every field keeps provenance",
        "merged_records": merged_records,
        "coverage": coverage,
        "uncertainty": uncertainty,
    }
    write_json(args.out, result)
    print(json.dumps({"status": "ok", "summary": result["summary"], "merged_output": args.out}, ensure_ascii=False))


def validate_merged(inventory, merged):
    """Re-verify a merged audit against the raw inventory without the decisions file."""
    errors = []
    by_id = {item["record_id"]: item for item in inventory["records"]}
    db_names = {entry["name"] for entry in inventory["databases"]}
    priority = merged.get("field_priority")
    if not isinstance(priority, list) or sorted(priority) != sorted(db_names):
        errors.append("merged field_priority is not a permutation of input databases")
        priority = [entry["name"] for entry in inventory["databases"]]
    records = merged.get("merged_records")
    if not isinstance(records, list):
        return ["merged_records must be an array"]
    seen = {}
    cluster_ids = set()
    for item in records:
        if not isinstance(item, dict):
            errors.append("merged record is not an object")
            continue
        cid = clean_text(item.get("cluster_id"))
        if not cid or cid in cluster_ids:
            errors.append(f"missing or duplicate cluster_id {cid!r}")
            continue
        cluster_ids.add(cid)
        members = item.get("members")
        if not isinstance(members, list) or not members:
            errors.append(f"{cid}: empty members")
            continue
        member_records = []
        for rid in members:
            if rid not in by_id:
                errors.append(f"{cid}: unknown member {rid!r}")
            elif rid in seen:
                errors.append(f"{cid}: record {rid} appears in multiple clusters")
            else:
                seen[rid] = cid
                member_records.append(by_id[rid])
        if len(member_records) != len(members):
            continue
        if item.get("basis") == "single_record" and len(members) != 1:
            errors.append(f"{cid}: single_record basis with multiple members")
        if item.get("basis") == "doi_exact":
            keys = {record["norm"]["doi_key"] for record in member_records}
            if "" in keys or len(keys) != 1:
                errors.append(f"{cid}: doi_exact members do not share one normalized DOI")
        fields = item.get("fields")
        if not isinstance(fields, dict) or set(fields) != set(MERGE_FIELDS):
            errors.append(f"{cid}: fields must cover {MERGE_FIELDS}")
            continue
        for field in MERGE_FIELDS:
            entry = fields[field]
            if not isinstance(entry, dict) or entry.get("status") not in {"filled", "missing"}:
                errors.append(f"{cid}.{field}: invalid field entry")
                continue
            if entry["status"] == "missing":
                if field_values(member_records, field):
                    errors.append(f"{cid}.{field}: marked missing although a member provides a value")
                continue
            provenance = entry.get("provenance")
            if not isinstance(provenance, dict) or provenance.get("record_id") not in by_id:
                errors.append(f"{cid}.{field}: provenance must reference an input record")
                continue
            record = by_id[provenance["record_id"]]
            if provenance["record_id"] not in members:
                errors.append(f"{cid}.{field}: provenance record outside cluster")
            if provenance.get("source_path") != record["source_path"] or provenance.get("db") != record["db"]:
                errors.append(f"{cid}.{field}: provenance pointer does not match the raw record")
            raw_key, raw_value = raw_field(record["raw"], field)
            if provenance.get("raw_key") != raw_key:
                errors.append(f"{cid}.{field}: provenance raw_key does not match the raw record")
            expected = normalize_authors(raw_value) if field == "authors" else (normalize_year(raw_value) if field == "year" else clean_text(raw_value))
            if entry.get("value") != expected:
                errors.append(f"{cid}.{field}: merged value differs from the provenance raw value")
        actual_conflicts = cluster_conflicts(member_records)
        resolved = {entry.get("field") for entry in item.get("conflicts_resolved", []) if isinstance(entry, dict)}
        if resolved != set(actual_conflicts):
            errors.append(f"{cid}: conflicts_resolved does not match the actual member conflicts {sorted(actual_conflicts)}")
    missing = sorted(set(by_id) - set(seen))
    if missing:
        errors.append("merged audit omits input records: " + ", ".join(missing))
    expected_coverage = coverage_report(inventory, [item for item in records if isinstance(item, dict) and isinstance(item.get("fields"), dict)])
    if merged.get("coverage") != expected_coverage:
        errors.append("merged coverage report does not match recomputation from the inventory")
    summary = merged.get("summary", {})
    if summary.get("input_records") != inventory["record_count"] or summary.get("cluster_count") != len(records):
        errors.append("merged summary counts do not match the inventory")
    return errors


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
    merged = read_json(args.merged)
    result = read_json(args.result)
    errors = []
    warnings = []
    if inventory.get("inventory_verified") is not True:
        errors.append("inventory has not been explicitly verified against the input")
    errors.extend(f"merged audit: {message}" for message in validate_merged(inventory, merged))
    if merged.get("case_id") != inventory.get("case_id"):
        errors.append("merged audit case_id does not match input")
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
        for item in merged.get("merged_records", []):
            if isinstance(item, dict) and clean_text(item.get("cluster_id")) not in result_strings:
                errors.append(f"result.json has no traceable cluster_id {item.get('cluster_id')}")
        for record in inventory["records"]:
            if record["record_id"] not in result_strings:
                errors.append(f"result.json has no traceable raw record_id {record['record_id']}")
        if "merged_records" in result:
            entries = result["merged_records"]
            if not isinstance(entries, list):
                errors.append("result.merged_records must be an array")
            else:
                if len(entries) != len(merged.get("merged_records", [])):
                    errors.append(f"result.merged_records covers {len(entries)} of {len(merged.get('merged_records', []))} clusters")
                merged_by_id = {item["cluster_id"]: item for item in merged.get("merged_records", []) if isinstance(item, dict)}
                for entry in entries:
                    if not isinstance(entry, dict):
                        errors.append("result.merged_records entry is not an object")
                        continue
                    cid = clean_text(entry.get("cluster_id"))
                    if cid not in merged_by_id:
                        errors.append(f"result.merged_records contains unknown cluster {cid!r}")
                        continue
                    if "fields" in entry and entry["fields"] != merged_by_id[cid]["fields"]:
                        errors.append(f"result fields for {cid} differ from the validated merge (provenance included)")
        else:
            warnings.append("result has no standard merged_records array; per-field provenance needs manual verification")
    status = "invalid" if errors else "checked_with_warnings" if warnings else "checked"
    print(json.dumps({"status": status, "errors": errors[:60], "error_count": len(errors), "warnings": warnings}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Evidence-bound multi-database union search, dedup and merge")
    subparsers = parser.add_subparsers(dest="command", required=True)
    extract = subparsers.add_parser("extract")
    extract.add_argument("--case", required=True)
    extract.add_argument("--out", required=True)
    extract.add_argument("--db-path")
    extract.set_defaults(func=command_extract)
    merge = subparsers.add_parser("merge")
    merge.add_argument("--inventory", required=True)
    merge.add_argument("--decisions", required=True)
    merge.add_argument("--out", required=True)
    merge.set_defaults(func=command_merge)
    check = subparsers.add_parser("check")
    check.add_argument("--inventory", required=True)
    check.add_argument("--merged", required=True)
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
