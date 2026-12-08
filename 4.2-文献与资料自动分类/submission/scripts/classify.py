#!/usr/bin/env python3
"""Evidence-bound classification, naming, deduplication and reversible batch organization.

Python 3.9+ standard library only. Deterministic: no timestamps, no network.
"""
import argparse
import hashlib
import json
import re
import shutil
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

TITLE_KEYS = ("title", "paper_title", "name", "题名", "标题")
FILENAME_KEYS = ("filename", "file_name", "file", "path", "文件名")
ID_KEYS = ("doc_id", "document_id", "record_id", "id", "key")
DUPLICATE_ACTIONS = {"unique", "canonical", "variant"}
VERSION_KINDS = {"published", "preprint", "supplement", "revision", "unknown"}
NAME_TOKENS = {"first_author", "year", "title_slug"}
FORBIDDEN = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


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
    if isinstance(value, str):
        return re.sub(r"\s+", " ", value).strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return ""


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def normalized_title(value):
    value = unicodedata.normalize("NFKC", clean_text(value)).casefold()
    return "".join(char for char in value if char.isalnum())


def normalized_doi(value):
    value = clean_text(value).casefold()
    value = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", value)
    value = re.sub(r"^doi:\s*", "", value)
    return value.rstrip(" .;,)]")


def slugify(value, limit=60):
    value = unicodedata.normalize("NFKC", clean_text(value))
    value = FORBIDDEN.sub(" ", value)
    value = re.sub(r"\s+", "-", value.strip())
    value = "".join(char for char in value if char.isalnum() or char in "-_")
    value = re.sub(r"-{2,}", "-", value).strip("-_")
    return value[:limit].rstrip("-_")


def first_author_of(record):
    authors = record.get("authors", record.get("author", ""))
    if isinstance(authors, list):
        for item in authors:
            if clean_text(item):
                return clean_text(item)
        return ""
    text = clean_text(authors)
    if not text:
        return ""
    return re.split(r"[;,，；]|\band\b", text)[0].strip()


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


def document_score(path, records):
    if not records or not all(isinstance(item, dict) for item in records):
        return -1
    attributed = sum(bool(first_value(item, TITLE_KEYS + FILENAME_KEYS)) for item in records)
    if not attributed:
        return -1
    hints = ("document", "doc", "paper", "record", "file", "material", "input")
    hint_score = 20 if any(hint in path.casefold() for hint in hints) else 0
    return attributed * 10 + len(records) + hint_score


def locate_documents(case):
    choices = []
    for path, value in iter_nodes(case):
        if isinstance(value, list):
            score = document_score(path, value)
            if score >= 0:
                choices.append((score, len(path), path, value))
    if not choices:
        leaf_names = {"documents", "docs", "papers", "files", "records", "materials"}
        empty = [(len(path), path, value) for path, value in iter_nodes(case) if isinstance(value, list) and not value and path.rsplit(".", 1)[-1] in leaf_names]
        if empty:
            _, path, records = min(empty)
            return path, records
        raise ValueError("Cannot locate documents; rerun with --documents-path JSON path")
    _, _, path, records = max(choices, key=lambda item: (item[0], -item[1]))
    return path, records


def resolve_documents_path(case, path):
    if not isinstance(path, str) or not path.startswith("$"):
        raise ValueError("--documents-path must be a JSON path starting with $")
    current = case
    for match in re.finditer(r"\.([^.[\]]+)|\[(\d+)\]", path):
        key, index = match.groups()
        if key is not None:
            if not isinstance(current, dict) or key not in current:
                raise ValueError(f"Documents path does not exist: {path}")
            current = current[key]
        else:
            if not isinstance(current, list) or int(index) >= len(current):
                raise ValueError(f"Documents path does not exist: {path}")
            current = current[int(index)]
    if not isinstance(current, list) or not all(isinstance(item, dict) for item in current):
        raise ValueError("--documents-path must identify an array of objects")
    return path, current


def field_strings(value, field, path="$"):
    found = []
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}"
            if key == field:
                if isinstance(child, str):
                    found.append((child_path, child))
                elif isinstance(child, (int, float)) and not isinstance(child, bool):
                    found.append((child_path, clean_text(child)))
                elif isinstance(child, list):
                    found.extend((child_path, clean_text(item)) for item in child if clean_text(item))
            found.extend(field_strings(child, field, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(field_strings(child, field, f"{path}[{index}]"))
    return found


def taxonomy_of(case):
    taxonomy = case.get("taxonomy", case.get("categories", []))
    if isinstance(taxonomy, dict):
        taxonomy = taxonomy.get("categories", [])
    if isinstance(taxonomy, list):
        return [clean_text(item) for item in taxonomy if clean_text(item)]
    return []


def command_extract(args):
    case = read_json(args.case)
    if not isinstance(case, dict):
        raise ValueError("case.json must be a JSON object")
    source_path, records = resolve_documents_path(case, args.documents_path) if args.documents_path else locate_documents(case)
    root = Path(args.root) if args.root else None
    used = set()
    documents = []
    for index, record in enumerate(records):
        base = first_value(record, ID_KEYS) or f"doc-{index + 1:03d}"
        doc_id = base
        suffix = 2
        while doc_id in used:
            doc_id = f"{base}#{suffix}"
            suffix += 1
        used.add(doc_id)
        content_hash, content_error = None, ""
        if isinstance(record.get("content"), str) and record["content"]:
            content_hash = sha256_bytes(record["content"].encode("utf-8"))
        elif record.get("path") and root is not None:
            try:
                content_hash = sha256_file(root / clean_text(record["path"]))
            except OSError as error:
                content_error = f"{error.__class__.__name__}: {error.strerror or error}"
        title = first_value(record, TITLE_KEYS)
        author = first_author_of(record)
        year = first_value(record, ("year", "publication_year", "published_year", "年份"))
        documents.append({
            "doc_id": doc_id,
            "input_index": index + 1,
            "source_path": f"{source_path}[{index}]",
            "filename": first_value(record, FILENAME_KEYS),
            "title": title,
            "first_author": author,
            "year": year,
            "doi": first_value(record, ("doi", "DOI")),
            "venue": first_value(record, ("venue", "journal", "publication", "container-title")),
            "doc_type": first_value(record, ("type", "doc_type", "publication_type", "genre")),
            "content_sha256": content_hash,
            "content_error": content_error,
            "metadata_missing": [name for name, value in (("title", title), ("first_author", author), ("year", year)) if not value],
            "exact_duplicate_group": "",
            "identity_group": "",
            "original": record,
        })
    by_hash = defaultdict(list)
    by_identity = defaultdict(list)
    for item in documents:
        if item["content_sha256"]:
            by_hash[item["content_sha256"]].append(item)
        doi = normalized_doi(item["doi"])
        title = normalized_title(item["title"])
        if doi:
            by_identity["doi:" + doi].append(item)
        elif len(title) >= 12 and item["first_author"] and item["year"]:
            by_identity["tay:" + title + "|" + item["first_author"].casefold() + "|" + item["year"]].append(item)
    for number, group in enumerate(sorted((g for g in by_hash.values() if len(g) > 1), key=lambda g: g[0]["doc_id"]), 1):
        for item in group:
            item["exact_duplicate_group"] = f"E{number:03d}"
    for number, group in enumerate(sorted((g for g in by_identity.values() if len(g) > 1), key=lambda g: g[0]["doc_id"]), 1):
        for item in group:
            item["identity_group"] = f"I{number:03d}"
    taxonomy = taxonomy_of(case)
    template = clean_text(case.get("naming_template")) or "{first_author}-{year}-{title_slug}"
    tokens = set(re.findall(r"\{(\w+)\}", template))
    if not tokens or not tokens <= NAME_TOKENS:
        raise ValueError(f"naming_template tokens must be a nonempty subset of {sorted(NAME_TOKENS)}")
    case_id = clean_text(case.get("case_id")) or clean_text(case.get("id"))
    payload = {
        "case_id": case_id,
        "documents_source_path": source_path,
        "documents_verified": False,
        "document_count": len(documents),
        "taxonomy": taxonomy,
        "naming_template": template,
        "output_contract": case.get("output_contract"),
        "documents": documents,
    }
    decisions = []
    for item in documents:
        grouped = bool(item["exact_duplicate_group"] or item["identity_group"])
        decisions.append({
            "doc_id": item["doc_id"],
            "category": "",
            "category_evidence": {"field": "", "quote": ""},
            "tags": [],
            "name_fields": {
                "first_author": {"value": None, "field": "", "quote": ""},
                "year": {"value": None, "field": "", "quote": ""},
            },
            "duplicate_action": "unreviewed" if grouped else "unique",
            "version_kind": "unknown",
            "canonical_doc_id": item["doc_id"],
            "rationale": "",
            "uncertainty": ["Replace this template with an evidence-based decision."],
        })
    write_json(Path(args.out) / "inventory.json", payload)
    write_json(Path(args.out) / "decisions.template.json", decisions)
    print(json.dumps({
        "status": "extracted",
        "requires_documents_verification": True,
        "case_id": case_id,
        "documents_source_path": source_path,
        "document_count": len(documents),
        "exact_duplicate_groups": len({d["exact_duplicate_group"] for d in documents if d["exact_duplicate_group"]}),
        "identity_groups": len({d["identity_group"] for d in documents if d["identity_group"]}),
        "taxonomy_missing": not taxonomy,
        "inventory": str(Path(args.out) / "inventory.json"),
        "decision_template": str(Path(args.out) / "decisions.template.json"),
    }, ensure_ascii=False))


def quote_in_field(record, field, quote):
    return any(quote in source for _, source in field_strings(record, field))


def validate_decisions(inventory, decisions):
    errors = []
    by_id = {item["doc_id"]: item for item in inventory["documents"]}
    taxonomy = set(inventory.get("taxonomy", []))
    if not isinstance(decisions, list):
        return ["decisions must be a JSON array"], {}
    seen = {}
    for position, item in enumerate(decisions, 1):
        if not isinstance(item, dict):
            errors.append(f"decision #{position}: not an object")
            continue
        doc_id = clean_text(item.get("doc_id"))
        if doc_id not in by_id:
            errors.append(f"decision #{position}: unknown doc_id {doc_id!r}")
            continue
        if doc_id in seen:
            errors.append(f"{doc_id}: duplicate decision")
            continue
        seen[doc_id] = item
        record = by_id[doc_id]["original"]
        category = clean_text(item.get("category"))
        if not category:
            errors.append(f"{doc_id}: category required")
        elif taxonomy and category not in taxonomy:
            errors.append(f"{doc_id}: category {category!r} is outside the task taxonomy")
        evidence = item.get("category_evidence")
        if not isinstance(evidence, dict) or not clean_text(evidence.get("quote")) or not clean_text(evidence.get("field")):
            errors.append(f"{doc_id}: category_evidence requires field and quote")
        elif not quote_in_field(record, evidence["field"], evidence["quote"]):
            errors.append(f"{doc_id}: category evidence quote not found verbatim in field {evidence['field']!r}")
        tags = item.get("tags")
        if not isinstance(tags, list) or not tags:
            errors.append(f"{doc_id}: at least one tag with verbatim evidence required")
        else:
            if len(tags) > 8:
                errors.append(f"{doc_id}: more than 8 tags; merge synonyms to control tag explosion")
            for number, tag in enumerate(tags, 1):
                if not isinstance(tag, dict) or not clean_text(tag.get("tag")):
                    errors.append(f"{doc_id}: tag #{number} needs a nonempty tag")
                    continue
                if len(clean_text(tag["tag"])) > 40:
                    errors.append(f"{doc_id}: tag #{number} exceeds 40 characters")
                if not clean_text(tag.get("field")) or not clean_text(tag.get("quote")):
                    errors.append(f"{doc_id}: tag #{number} needs field and quote")
                elif not quote_in_field(record, tag["field"], tag["quote"]):
                    errors.append(f"{doc_id}: tag #{number} quote not found verbatim in field {tag['field']!r}")
        name_fields = item.get("name_fields")
        if not isinstance(name_fields, dict):
            errors.append(f"{doc_id}: name_fields object required")
        else:
            for field in ("first_author", "year"):
                meta = name_fields.get(field)
                available = by_id[doc_id][field]
                if not isinstance(meta, dict):
                    errors.append(f"{doc_id}: name_fields.{field} object required")
                    continue
                value = meta.get("value")
                if not available:
                    if value is not None:
                        errors.append(f"{doc_id}: name_fields.{field} is missing in input; value must be null, do not invent it")
                    continue
                if not isinstance(value, str) or not value.strip():
                    errors.append(f"{doc_id}: name_fields.{field} requires the confirmed value")
                    continue
                quote = meta.get("quote")
                if not clean_text(meta.get("field")) or not isinstance(quote, str) or not quote.strip():
                    errors.append(f"{doc_id}: name_fields.{field} requires field and quote")
                elif not quote_in_field(record, meta["field"], quote):
                    errors.append(f"{doc_id}: name_fields.{field} quote not found verbatim in field {meta['field']!r}")
                elif value not in quote:
                    errors.append(f"{doc_id}: name_fields.{field} value must appear inside its evidence quote")
        action = item.get("duplicate_action")
        if action not in DUPLICATE_ACTIONS and action != "unreviewed":
            errors.append(f"{doc_id}: invalid duplicate_action")
        if action == "unreviewed":
            errors.append(f"{doc_id}: duplicate/identity candidate remains unreviewed")
        if item.get("version_kind") not in VERSION_KINDS:
            errors.append(f"{doc_id}: invalid version_kind")
        canonical = clean_text(item.get("canonical_doc_id"))
        if canonical not in by_id:
            errors.append(f"{doc_id}: canonical_doc_id must reference an input document")
        if action in {"unique", "canonical"} and canonical != doc_id:
            errors.append(f"{doc_id}: {action} requires canonical_doc_id=self")
        if action == "variant" and canonical == doc_id:
            errors.append(f"{doc_id}: variant cannot be its own canonical")
        if not clean_text(item.get("rationale")):
            errors.append(f"{doc_id}: rationale required")
    missing = sorted(set(by_id) - set(seen))
    if missing:
        errors.append("missing decisions: " + ", ".join(missing))
    for doc_id, item in seen.items():
        if item.get("duplicate_action") != "variant":
            continue
        canonical = clean_text(item.get("canonical_doc_id"))
        if canonical not in seen:
            continue
        mine, target = by_id[doc_id], by_id[canonical]
        same_exact = mine["exact_duplicate_group"] and mine["exact_duplicate_group"] == target["exact_duplicate_group"]
        same_identity = mine["identity_group"] and mine["identity_group"] == target["identity_group"]
        if not same_exact and not same_identity:
            errors.append(f"{doc_id}: variant must share an exact-hash or identity group with its canonical")
        if seen[canonical].get("duplicate_action") != "canonical":
            errors.append(f"{doc_id}: variant must point to a canonical record")
        if not same_exact:
            if item.get("version_kind") not in {"published", "preprint", "supplement", "revision"}:
                errors.append(f"{doc_id}: version variant requires an explicit version_kind")
    groups = defaultdict(list)
    for doc_id, item in seen.items():
        if item.get("duplicate_action") in {"canonical", "variant"}:
            canonical = clean_text(item.get("canonical_doc_id"))
            groups[canonical].append(item)
    for canonical, members in groups.items():
        canonicals = [m for m in members if m.get("duplicate_action") == "canonical"]
        if len(canonicals) != 1:
            errors.append(f"group of {canonical}: must contain exactly one canonical record")
    return errors, seen


def command_organize(args):
    inventory = read_json(args.inventory)
    if inventory.get("documents_verified") is not True:
        print(json.dumps({"status": "invalid", "errors": ["documents_verified must be true after comparing every inventory entry with the raw input"]}, ensure_ascii=False))
        raise SystemExit(1)
    decisions = read_json(args.decisions)
    errors, checked = validate_decisions(inventory, decisions)
    if errors:
        print(json.dumps({"status": "invalid", "error_count": len(errors), "errors": errors[:30]}, ensure_ascii=False, indent=2))
        raise SystemExit(1)
    template = inventory["naming_template"]
    entries = []
    for item in inventory["documents"]:
        decision = checked[item["doc_id"]]
        fields = {
            "first_author": slugify(clean_text(decision["name_fields"]["first_author"].get("value")) or "", 30) or "NA",
            "year": slugify(clean_text(decision["name_fields"]["year"].get("value")) or "", 8) or "NA",
            "title_slug": slugify(item["title"], 60) or "NA",
        }
        base = template.format(**fields)
        base = FORBIDDEN.sub("-", base).strip("-") or "NA"
        extension = Path(item["filename"]).suffix.lower()
        action = "archive" if decision["duplicate_action"] == "variant" else "move"
        prefix = "_archive/" + decision["category"] if action == "archive" else decision["category"]
        entries.append({
            "doc_id": item["doc_id"],
            "input_index": item["input_index"],
            "source": item["filename"] or clean_text(item["original"].get("path")),
            "source_path": item["source_path"],
            "action": action,
            "base_name": base + extension,
            "target_path": prefix + "/" + base + extension,
            "category": decision["category"],
            "tags": decision["tags"],
            "category_evidence": decision["category_evidence"],
            "name_fields": decision["name_fields"],
            "metadata_missing": item["metadata_missing"],
            "content_sha256": item["content_sha256"],
            "duplicate_action": decision["duplicate_action"],
            "version_kind": decision["version_kind"],
            "canonical_doc_id": decision["canonical_doc_id"],
            "rationale": decision["rationale"],
            "uncertainty": decision.get("uncertainty", []),
        })
    collisions = []
    by_target = defaultdict(list)
    for entry in entries:
        by_target[entry["target_path"]].append(entry)
    for target, group in sorted(by_target.items()):
        if len(group) < 2:
            continue
        group.sort(key=lambda entry: entry["doc_id"])
        for number, entry in enumerate(group[1:], 2):
            stem = entry["target_path"][:len(entry["target_path"]) - len(Path(entry["target_path"]).suffix)]
            entry["target_path"] = f"{stem}-{number}{Path(entry['target_path']).suffix}"
            collisions.append({"original_target": target, "doc_id": entry["doc_id"], "resolved_target": entry["target_path"]})
    payload = {
        "case_id": inventory["case_id"],
        "status": "planned",
        "naming_template": template,
        "naming_policy": "slug: NFKC, forbidden chars removed, spaces->'-', 60-char title cap; missing fields -> 'NA'; collisions -> deterministic '-N' suffix by doc_id order; variants archived under _archive/, never overwritten",
        "summary": {
            "input_count": inventory["document_count"],
            "planned_count": len(entries),
            "move_count": sum(e["action"] == "move" for e in entries),
            "archive_count": sum(e["action"] == "archive" for e in entries),
            "collision_count": len(collisions),
        },
        "collisions": collisions,
        "entries": entries,
        "rollback": [{"from": entry["target_path"], "to": entry["source"]} for entry in entries],
    }
    write_json(args.out, payload)
    print(json.dumps({"status": "ok", "summary": payload["summary"], "plan": args.out}, ensure_ascii=False))


def command_apply(args):
    plan = read_json(args.plan)
    root = Path(args.root)
    dest = Path(args.dest)
    entries = []
    for item in plan["entries"]:
        log = {
            "doc_id": item["doc_id"],
            "action": item["action"],
            "source": item["source"],
            "target": item["target_path"],
            "sha256_expected": item["content_sha256"],
            "sha256_after": None,
            "status": "failed",
            "error": "",
        }
        source = root / item["source"]
        target = dest / item["target_path"]
        try:
            if not source.is_file():
                log["error"] = "source file absent under --root"
            elif item["content_sha256"] and sha256_file(source) != item["content_sha256"]:
                log["error"] = "source hash changed since extract; refusing to organize stale content"
            elif target.exists():
                after = sha256_file(target)
                log["sha256_after"] = after
                if after == sha256_file(source):
                    log["status"] = "already_present"
                else:
                    log["error"] = "destination exists with different content; refusing to overwrite"
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
                after = sha256_file(target)
                log["sha256_after"] = after
                if item["content_sha256"] and after != item["content_sha256"]:
                    log["error"] = "post-copy hash mismatch; corrupted copy removed"
                    target.unlink()
                else:
                    log["status"] = "copied"
        except OSError as error:
            log["error"] = f"{error.__class__.__name__}: {error.strerror or error}"
        entries.append(log)
    summary = {
        "planned_count": len(entries),
        "copied": sum(e["status"] == "copied" for e in entries),
        "already_present": sum(e["status"] == "already_present" for e in entries),
        "failed": sum(e["status"] == "failed" for e in entries),
    }
    payload = {
        "case_id": plan["case_id"],
        "dest": str(dest),
        "plan_sha256": sha256_bytes(Path(args.plan).read_bytes()),
        "status": "complete" if summary["failed"] == 0 else "partial",
        "summary": summary,
        "entries": entries,
    }
    write_json(args.out, payload)
    print(json.dumps({"status": "ok" if summary["failed"] == 0 else "partial", "summary": summary, "log": args.out}, ensure_ascii=False))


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
            branches = schema[keyword]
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


def command_check(args):
    inventory = read_json(args.inventory)
    plan = read_json(args.plan)
    result = read_json(args.result)
    errors, warnings = [], []
    if inventory.get("documents_verified") is not True:
        errors.append("documents source has not been explicitly verified")
    by_id = {item["doc_id"]: item for item in inventory["documents"]}
    entries = plan.get("entries")
    if not isinstance(entries, list):
        errors.append("plan must contain an entries array")
        entries = []
    plan_by_id = {}
    decisions_view = []
    for entry in entries:
        if not isinstance(entry, dict):
            errors.append("plan entry is not an object")
            continue
        doc_id = clean_text(entry.get("doc_id"))
        if doc_id not in by_id:
            errors.append(f"plan references unknown doc_id {doc_id!r}")
            continue
        if doc_id in plan_by_id:
            errors.append(f"plan has duplicate entry for {doc_id}")
            continue
        plan_by_id[doc_id] = entry
        decisions_view.append({key: entry[key] for key in ("doc_id", "category", "category_evidence", "tags", "name_fields", "duplicate_action", "version_kind", "canonical_doc_id", "rationale", "uncertainty") if key in entry})
    missing = sorted(set(by_id) - set(plan_by_id))
    if missing:
        errors.append("plan does not cover: " + ", ".join(missing))
    revalidation, _ = validate_decisions(inventory, decisions_view)
    errors.extend(f"plan decision: {message}" for message in revalidation)
    targets = [entry.get("target_path") for entry in entries if isinstance(entry, dict)]
    if len(targets) != len(set(targets)):
        errors.append("plan target paths are not unique; collisions must be resolved")
    log = read_json(args.log) if args.log else None
    failed = 0
    if log is not None:
        logged = {clean_text(e.get("doc_id")) for e in log.get("entries", []) if isinstance(e, dict)}
        if logged != set(by_id):
            errors.append("apply log does not cover exactly the input documents")
        failed = sum(e.get("status") == "failed" for e in log.get("entries", []) if isinstance(e, dict))
        dest = Path(log.get("dest", ""))
        for entry in log.get("entries", []):
            if isinstance(entry, dict) and entry.get("status") in {"copied", "already_present"}:
                try:
                    expected = entry.get("sha256_expected")
                    if expected and sha256_file(dest / clean_text(entry.get("target"))) != expected:
                        errors.append(f"{entry.get('doc_id')}: organized copy hash does not match source")
                except OSError:
                    errors.append(f"{entry.get('doc_id')}: organized copy missing at {entry.get('target')!r}")
    if not isinstance(result, dict):
        errors.append("result.json must contain a JSON object")
        result = {}
    if "case_id" not in result:
        errors.append("missing case_id")
    elif inventory.get("case_id") and result["case_id"] != inventory["case_id"]:
        errors.append("case_id does not match input")
    status = clean_text(result.get("status", result.get("run_status"))).casefold()
    if not status:
        errors.append("missing honest status field")
    elif status in {"partial", "incomplete", "failed", "running", "pending"}:
        errors.append("partial or unfinished result cannot pass final delivery check")
    elif status == "complete" and failed:
        errors.append(f"result claims complete but the apply log has {failed} failed entries")
    if not any(key in result for key in ("uncertainty", "uncertainties", "limitations")):
        warnings.append("no recognizable uncertainty/limitations field; confirm output_contract")
    contract = inventory.get("output_contract")
    if isinstance(contract, dict) and any(key in contract for key in ("type", "properties", "required", "items", "$ref", "oneOf", "anyOf", "allOf")):
        validate_schema(result, contract, "$", errors)
    elif contract is not None:
        warnings.append("output_contract is not machine-readable JSON Schema; manually verify every original field")
    else:
        warnings.append("no machine-readable output_contract; manually verify every original required field")
    result_strings = set(scalar_strings(result))
    for doc_id in by_id:
        if doc_id not in result_strings:
            errors.append(f"result.json has no traceable identifier for {doc_id}")
    if "documents" in result:
        result_entries = result["documents"]
        if not isinstance(result_entries, list):
            errors.append("result.documents must be an array")
        else:
            if len(result_entries) != inventory["document_count"]:
                errors.append(f"result.documents covers {len(result_entries)} of {inventory['document_count']} documents")
            for index, entry in enumerate(result_entries):
                if not isinstance(entry, dict):
                    errors.append(f"result.documents[{index}] is not an object")
                    continue
                doc_id = clean_text(entry.get("doc_id"))
                planned = plan_by_id.get(doc_id)
                if planned is None:
                    errors.append(f"result.documents[{index}] has unknown doc_id {doc_id!r}")
                    continue
                if "category" in entry and entry["category"] != planned["category"]:
                    errors.append(f"result category mismatch for {doc_id}")
                if "target_path" in entry and entry["target_path"] != planned["target_path"]:
                    errors.append(f"result target_path mismatch for {doc_id}")
                if "duplicate_action" in entry and entry["duplicate_action"] != planned["duplicate_action"]:
                    errors.append(f"result duplicate_action mismatch for {doc_id}")
                entry_strings = scalar_strings({key: value for key, value in entry.items() if key != "target_path"})
                quotes = [planned["category_evidence"]["quote"]] + [tag["quote"] for tag in planned["tags"]]
                if not any(any(quote in text for text in entry_strings) for quote in quotes):
                    errors.append(f"result has no verbatim evidence quote for {doc_id}")
                if not any(clean_text(entry.get(key)) for key in ("rationale", "reason", "justification", "归属依据")):
                    errors.append(f"result has no rationale for {doc_id}")
    else:
        warnings.append("result has no standard documents array; per-document semantics need manual verification")
    state = "invalid" if errors else "checked_with_warnings" if warnings else "checked"
    print(json.dumps({"status": state, "errors": errors[:60], "error_count": len(errors), "warnings": warnings}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Evidence-bound literature classification, naming and deduplication")
    subparsers = parser.add_subparsers(dest="command", required=True)
    extract = subparsers.add_parser("extract")
    extract.add_argument("--case", required=True)
    extract.add_argument("--out", required=True)
    extract.add_argument("--root")
    extract.add_argument("--documents-path")
    extract.set_defaults(func=command_extract)
    organize = subparsers.add_parser("organize")
    organize.add_argument("--inventory", required=True)
    organize.add_argument("--decisions", required=True)
    organize.add_argument("--out", required=True)
    organize.set_defaults(func=command_organize)
    apply_cmd = subparsers.add_parser("apply")
    apply_cmd.add_argument("--plan", required=True)
    apply_cmd.add_argument("--root", required=True)
    apply_cmd.add_argument("--dest", required=True)
    apply_cmd.add_argument("--out", required=True)
    apply_cmd.set_defaults(func=command_apply)
    check = subparsers.add_parser("check")
    check.add_argument("--inventory", required=True)
    check.add_argument("--plan", required=True)
    check.add_argument("--result", required=True)
    check.add_argument("--log")
    check.set_defaults(func=command_check)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as error:
        print(json.dumps({"status": "error", "message": str(error)}, ensure_ascii=False))
        raise SystemExit(2)


if __name__ == "__main__":
    main()
