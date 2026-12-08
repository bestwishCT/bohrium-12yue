#!/usr/bin/env python3
"""Annotation extraction, structured notes, explainable links and retrieval.

Every annotation anchor is verified verbatim against the declared page of the
actual document; every note claim must point to a supporting source fragment;
every link needs a shared entity present verbatim at both ends.
Python 3.9+ standard library only. Deterministic: no timestamps, no network.
"""
import argparse
import hashlib
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

ANNOTATION_TYPES = {"highlight", "underline", "margin_note", "handwritten"}
NOTE_KINDS = {"question", "method", "conclusion", "reusable_point", "open_doubt"}
STOPWORD_ENTITIES = {"方法", "研究", "结果", "数据", "结论", "实验", "分析", "论文", "问题",
                     "method", "methods", "result", "results", "data", "study", "paper", "the", "and"}
VERSION_SUFFIX = re.compile(
    r"(?:[_\-. ](?:v\d+|ver\d+|version\d+|final|rev\d+|backup|old|copy|副本|备份|最终|修改|\(\d+\)|\d{8}|\d{4}-\d{2}-\d{2}))+$",
    re.IGNORECASE,
)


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


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def normalized_stem(name):
    stem = Path(name).stem
    stem = VERSION_SUFFIX.sub("", stem)
    return re.sub(r"[\s_\-]+$", "", stem).casefold()


def tokens_of(text):
    text = text.casefold()
    tokens = set(re.findall(r"[a-z0-9_]+", text))
    cjk = re.findall(r"[\u4e00-\u9fff]", text)
    for index in range(len(cjk) - 1):
        tokens.add(cjk[index] + cjk[index + 1])
    if len(cjk) == 1:
        tokens.add(cjk[0])
    return tokens


def register_documents(root):
    documents = []
    walk_errors = []

    def onerror(error):
        failed = getattr(error, "filename", "") or ""
        rel = os.path.relpath(failed, root) if failed else "."
        walk_errors.append({"relpath": rel, "error": f"walk error: {error.__class__.__name__}"})

    relpaths = []
    for current, dirs, names in os.walk(root, onerror=onerror, followlinks=False):
        dirs.sort()
        for name in sorted(names):
            full = Path(current) / name
            if full.is_symlink():
                walk_errors.append({"relpath": full.relative_to(root).as_posix(), "error": "symlink not followed"})
                continue
            relpaths.append(full.relative_to(root).as_posix())
    relpaths.sort()
    for rel in relpaths:
        full = root / rel
        entry = {"relpath": rel, "sha256": None, "readable": False, "error": "", "page_count": 0,
                 "duplicate_of": "", "version_candidate_group": ""}
        try:
            entry["sha256"] = sha256_file(full)
            text = full.read_text(encoding="utf-8")
            entry["readable"] = True
            entry["page_count"] = len(text.split("\f"))
        except UnicodeDecodeError:
            entry["error"] = "not UTF-8 text; no text layer extracted"
        except OSError as error:
            entry["error"] = f"{error.__class__.__name__}: {error.strerror or error}"
        documents.append(entry)
    by_hash = defaultdict(list)
    by_stem = defaultdict(list)
    for entry in documents:
        if entry["readable"]:
            by_hash[entry["sha256"]].append(entry)
            by_stem[normalized_stem(entry["relpath"])].append(entry)
    for group in by_hash.values():
        if len(group) > 1:
            group.sort(key=lambda item: item["relpath"])
            for entry in group[1:]:
                entry["duplicate_of"] = group[0]["relpath"]
    for number, group in enumerate(sorted((g for g in by_stem.values() if len(g) > 1), key=lambda g: g[0]["relpath"]), 1):
        if len({entry["sha256"] for entry in group}) > 1:
            for entry in group:
                entry["version_candidate_group"] = f"V{number:03d}"
    return documents, sorted(walk_errors, key=lambda item: item["relpath"])


def command_extract(args):
    root = Path(args.root)
    if not root.is_dir():
        raise ValueError(f"--root is not a directory: {root}")
    source = read_json(args.annotations)
    raw = source.get("annotations") if isinstance(source, dict) else None
    if not isinstance(raw, list):
        raise ValueError("annotations file must be an object with an annotations array")
    documents, walk_errors = register_documents(root)
    by_rel = {entry["relpath"]: entry for entry in documents}
    pages_cache = {}

    def pages_of(rel):
        if rel not in pages_cache:
            pages_cache[rel] = (root / rel).read_text(encoding="utf-8").split("\f")
        return pages_cache[rel]

    valid, invalid = [], []
    used = set()
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            invalid.append({"annotation_id": f"raw#{index}", "reason": "annotation is not an object"})
            continue
        annotation_id = clean_text(item.get("annotation_id") or item.get("id")) or f"A{index:03d}"
        base = annotation_id
        suffix = 2
        while annotation_id in used:
            annotation_id = f"{base}#{suffix}"
            suffix += 1
        used.add(annotation_id)
        rel = clean_text(item.get("file"))
        annotation_type = item.get("type")
        color = item.get("color")
        quote = item.get("quote")
        comment = item.get("comment", "")
        page = item.get("page")
        record = {"annotation_id": annotation_id, "file": rel, "original_file": rel,
                  "page": page, "type": annotation_type, "color": color,
                  "quote": quote if isinstance(quote, str) else "", "comment": comment if isinstance(comment, str) else ""}
        reason = ""
        if rel not in by_rel:
            reason = f"file {rel!r} is not inside the materials root (bad path or missing file)"
        elif not by_rel[rel]["readable"]:
            reason = f"file {rel!r} unreadable: {by_rel[rel]['error']}"
        elif annotation_type not in ANNOTATION_TYPES:
            reason = f"invalid annotation type {annotation_type!r}; types must stay distinct"
        elif not isinstance(color, str):
            reason = "color must be a string (keep the original color meaning)"
        elif not isinstance(page, int) or isinstance(page, bool) or not 1 <= page <= by_rel[rel]["page_count"]:
            reason = f"page {page!r} out of range 1..{by_rel[rel]['page_count']}"
        elif not isinstance(quote, str) or not quote.strip():
            reason = "empty annotation quote"
        else:
            pages = pages_of(rel)
            if quote in pages[page - 1]:
                record["anchor_status"] = "verified"
            else:
                found = [number for number, text in enumerate(pages, 1) if quote in text]
                if found:
                    reason = f"anchor_mismatch: quote found verbatim on page {found[0]}, not declared page {page}"
                else:
                    reason = "quote_not_in_document: quote does not appear verbatim anywhere in the file"
        if reason:
            record["reason"] = reason
            invalid.append(record)
        else:
            canonical = by_rel[rel]["duplicate_of"]
            if canonical:
                record["original_file"] = rel
                record["file"] = canonical
                record["merged_from_duplicate"] = True
            else:
                record["merged_from_duplicate"] = False
            record["file_sha256"] = by_rel[record["file"]]["sha256"]
            valid.append(record)
    case_id, contract = "", None
    if args.case:
        case = read_json(args.case)
        if isinstance(case, dict):
            case_id = clean_text(case.get("case_id")) or clean_text(case.get("id"))
            contract = case.get("output_contract")
    payload = {
        "root": str(root),
        "case_id": case_id,
        "output_contract": contract,
        "extract_verified": False,
        "documents": documents,
        "walk_errors": walk_errors,
        "annotation_count": len(raw),
        "valid_count": len(valid),
        "annotations": valid,
        "invalid_annotations": invalid,
    }
    write_json(Path(args.out) / "inventory.json", payload)
    write_json(Path(args.out) / "notes.template.json", {"notes": [], "links": [], "parked": []})
    print(json.dumps({
        "status": "extracted",
        "requires_extract_verification": True,
        "case_id": case_id,
        "document_count": len(documents),
        "annotation_count": len(raw),
        "valid_count": len(valid),
        "invalid_count": len(invalid),
        "merged_duplicates": sum(item["merged_from_duplicate"] for item in valid),
        "inventory": str(Path(args.out) / "inventory.json"),
    }, ensure_ascii=False))


def annotation_text(annotation):
    return "\n".join([annotation["quote"], annotation["comment"]])


def validate_notes(inventory, notes_doc):
    errors = []
    annotations = {item["annotation_id"]: item for item in inventory["annotations"]}
    invalid_ids = {clean_text(item.get("annotation_id")) for item in inventory["invalid_annotations"]}
    if not isinstance(notes_doc, dict):
        return ["notes document must be an object"], {}
    notes = notes_doc.get("notes")
    links = notes_doc.get("links", [])
    parked = notes_doc.get("parked", [])
    if not isinstance(notes, list) or not isinstance(links, list) or not isinstance(parked, list):
        return ["notes, links and parked must be arrays"], {}
    by_id = {}
    covered = set()
    for position, note in enumerate(notes, 1):
        if not isinstance(note, dict):
            errors.append(f"note #{position}: not an object")
            continue
        note_id = clean_text(note.get("note_id"))
        if not note_id:
            errors.append(f"note #{position}: note_id required")
            continue
        if note_id in by_id:
            errors.append(f"{note_id}: duplicate note_id")
            continue
        by_id[note_id] = note
        if note.get("kind") not in NOTE_KINDS:
            errors.append(f"{note_id}: invalid kind; use {sorted(NOTE_KINDS)}")
        if not clean_text(note.get("title")) or not clean_text(note.get("claim")):
            errors.append(f"{note_id}: title and claim required")
        annotation_ids = note.get("annotation_ids")
        if not isinstance(annotation_ids, list) or not annotation_ids:
            errors.append(f"{note_id}: at least one supporting annotation required")
            annotation_ids = []
        for annotation_id in annotation_ids:
            annotation_id = clean_text(annotation_id)
            if annotation_id in invalid_ids:
                errors.append(f"{note_id}: annotation {annotation_id} failed anchor verification; park it with a reason instead of citing it")
            elif annotation_id not in annotations:
                errors.append(f"{note_id}: unknown annotation_id {annotation_id!r}")
            else:
                covered.add(annotation_id)
        evidence = note.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"{note_id}: at least one evidence item pointing to a source fragment required")
            continue
        for number, proof in enumerate(evidence, 1):
            if not isinstance(proof, dict):
                errors.append(f"{note_id}: evidence #{number} not an object")
                continue
            annotation_id = clean_text(proof.get("annotation_id"))
            quote = proof.get("quote")
            if annotation_id not in [clean_text(a) for a in annotation_ids]:
                errors.append(f"{note_id}: evidence #{number} annotation must be among the note's annotation_ids")
                continue
            if annotation_id not in annotations:
                continue
            if not isinstance(quote, str) or not quote.strip():
                errors.append(f"{note_id}: evidence #{number} empty quote")
            elif quote not in annotation_text(annotations[annotation_id]):
                errors.append(f"{note_id}: evidence #{number} quote not found verbatim in annotation {annotation_id}; a note claim must point to its supporting source fragment")
    parked_ids = set()
    for position, item in enumerate(parked, 1):
        if not isinstance(item, dict):
            errors.append(f"parked #{position}: not an object")
            continue
        annotation_id = clean_text(item.get("annotation_id"))
        if annotation_id not in annotations and annotation_id not in invalid_ids:
            errors.append(f"parked #{position}: unknown annotation_id {annotation_id!r}")
            continue
        if annotation_id in parked_ids:
            errors.append(f"parked #{position}: duplicate parked annotation {annotation_id}")
            continue
        parked_ids.add(annotation_id)
        if not clean_text(item.get("reason")):
            errors.append(f"parked {annotation_id}: reason required")
        if annotation_id in covered:
            errors.append(f"parked {annotation_id}: already supported by a note; do not park it too")
    uncovered = sorted((set(annotations) | invalid_ids) - covered - parked_ids)
    if uncovered:
        errors.append("annotations not covered by any note or parked entry: " + ", ".join(uncovered))

    def supported_text(note_id):
        note = by_id[note_id]
        parts = [clean_text(note.get("title")), clean_text(note.get("claim"))]
        for proof in note.get("evidence", []):
            if isinstance(proof, dict) and isinstance(proof.get("quote"), str):
                parts.append(proof["quote"])
        for annotation_id in note.get("annotation_ids", []):
            annotation = annotations.get(clean_text(annotation_id))
            if annotation:
                parts.append(annotation_text(annotation))
        return "\n".join(parts)

    seen_links = set()
    for position, link in enumerate(links, 1):
        if not isinstance(link, dict):
            errors.append(f"link #{position}: not an object")
            continue
        left = clean_text(link.get("from_note"))
        right = clean_text(link.get("to_note"))
        entity = clean_text(link.get("entity"))
        if left not in by_id or right not in by_id:
            errors.append(f"link #{position}: from_note/to_note must reference existing notes")
            continue
        if left == right:
            errors.append(f"link #{position}: self-link is not a knowledge association")
            continue
        if not entity or len(entity) < 2:
            errors.append(f"link #{position}: entity must be at least 2 characters")
            continue
        if entity.casefold() in STOPWORD_ENTITIES:
            errors.append(f"link #{position}: entity {entity!r} is a generic stopword; sharing it is not an explainable association")
            continue
        key = (min(left, right), max(left, right), entity.casefold())
        if key in seen_links:
            errors.append(f"link #{position}: duplicate link")
            continue
        seen_links.add(key)
        left_text, right_text = supported_text(left).casefold(), supported_text(right).casefold()
        if entity.casefold() not in left_text or entity.casefold() not in right_text:
            errors.append(f"link #{position}: entity {entity!r} must appear verbatim at both ends; keyword coincidence is not a link")
            continue
        for side, text in (("from_quote", left_text), ("to_quote", right_text)):
            quote = link.get(side)
            if not isinstance(quote, str) or not quote.strip():
                errors.append(f"link #{position}: {side} required as the verbatim basis")
            elif quote.casefold() not in text:
                errors.append(f"link #{position}: {side} not found verbatim in the note's supported text")
            elif entity.casefold() not in quote.casefold():
                errors.append(f"link #{position}: {side} must contain the shared entity")
    return errors, by_id


def command_build(args):
    inventory = read_json(args.inventory)
    if inventory.get("extract_verified") is not True:
        print(json.dumps({"status": "invalid", "errors": ["extract_verified must be true after comparing every anchor with the actual documents"]}, ensure_ascii=False))
        raise SystemExit(1)
    notes_doc = read_json(args.notes)
    errors, by_id = validate_notes(inventory, notes_doc)
    if errors:
        print(json.dumps({"status": "invalid", "error_count": len(errors), "errors": errors[:30]}, ensure_ascii=False, indent=2))
        raise SystemExit(1)
    annotations = {item["annotation_id"]: item for item in inventory["annotations"]}
    documents = {entry["relpath"]: entry for entry in inventory["documents"]}
    warnings = []
    version_groups = defaultdict(set)
    for annotation in inventory["annotations"]:
        group = documents[annotation["file"]]["version_candidate_group"]
        if group:
            version_groups[group].add(annotation["file"])
    for group, files in sorted(version_groups.items()):
        if len(files) > 1:
            warnings.append(f"annotations span version candidate group {group}: {', '.join(sorted(files))}; confirm version relations before merging conclusions")
    notes = []
    for note in notes_doc["notes"]:
        enriched = dict(note)
        enriched["sources"] = [
            {"annotation_id": clean_text(annotation_id),
             "file": annotations[clean_text(annotation_id)]["file"],
             "page": annotations[clean_text(annotation_id)]["page"],
             "type": annotations[clean_text(annotation_id)]["type"]}
            for annotation_id in note["annotation_ids"]
        ]
        notes.append(enriched)
    payload = {
        "case_id": inventory["case_id"],
        "status": "built",
        "documents": inventory["documents"],
        "annotations": inventory["annotations"],
        "invalid_annotations": inventory["invalid_annotations"],
        "notes": notes,
        "links": notes_doc.get("links", []),
        "parked": notes_doc.get("parked", []),
        "warnings": warnings,
        "summary": {
            "annotation_count": inventory["annotation_count"],
            "valid_count": inventory["valid_count"],
            "note_count": len(notes),
            "link_count": len(notes_doc.get("links", [])),
            "parked_count": len(notes_doc.get("parked", [])),
        },
    }
    write_json(args.out, payload)
    print(json.dumps({"status": "ok", "summary": payload["summary"], "warnings": warnings, "store": args.out}, ensure_ascii=False))


def command_search(args):
    store = read_json(args.store)
    if args.topk <= 0:
        raise ValueError("--topk must be > 0")
    query_tokens = tokens_of(args.query)
    annotations = {item["annotation_id"]: item for item in store["annotations"]}
    hits = []
    for note in store["notes"]:
        parts = [clean_text(note.get("title")), clean_text(note.get("claim"))]
        for annotation_id in note.get("annotation_ids", []):
            annotation = annotations.get(clean_text(annotation_id))
            if annotation:
                parts.append(annotation_text(annotation))
        overlap = query_tokens & tokens_of("\n".join(parts))
        if overlap:
            hits.append({
                "note_id": note["note_id"],
                "kind": note["kind"],
                "claim": note["claim"],
                "score": len(overlap),
                "matched_tokens": sorted(overlap),
                "sources": note.get("sources", []),
            })
    hits.sort(key=lambda hit: (-hit["score"], hit["note_id"]))
    print(json.dumps({"status": "ok", "query": args.query, "hits": hits[:args.topk]}, ensure_ascii=False, indent=2))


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
    store = read_json(args.store)
    result = read_json(args.result)
    errors, warnings = [], []
    if inventory.get("extract_verified") is not True:
        errors.append("extract has not been explicitly verified against the documents")
    notes_doc = {"notes": store.get("notes", []), "links": store.get("links", []), "parked": store.get("parked", [])}
    revalidation, by_id = validate_notes(inventory, notes_doc)
    errors.extend(f"store: {message}" for message in revalidation)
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
    for annotation in inventory["annotations"] + inventory["invalid_annotations"]:
        annotation_id = clean_text(annotation.get("annotation_id"))
        if annotation_id and annotation_id not in result_strings:
            errors.append(f"result.json has no traceable identifier for annotation {annotation_id}")
    for note_id in by_id:
        if note_id not in result_strings:
            errors.append(f"result.json has no traceable identifier for note {note_id}")
    if "notes" in result:
        entries = result["notes"]
        if not isinstance(entries, list):
            errors.append("result.notes must be an array")
        else:
            if len(entries) != len(by_id):
                errors.append(f"result.notes covers {len(entries)} of {len(by_id)} notes")
            for position, entry in enumerate(entries, 1):
                if not isinstance(entry, dict):
                    errors.append(f"result.notes[{position - 1}] is not an object")
                    continue
                note_id = clean_text(entry.get("note_id"))
                validated = by_id.get(note_id)
                if validated is None:
                    errors.append(f"result.notes[{position - 1}] has unknown note_id {note_id!r}")
                    continue
                if "kind" in entry and entry["kind"] != validated["kind"]:
                    errors.append(f"result kind mismatch for {note_id}")
                if "claim" in entry and clean_text(entry["claim"]) != clean_text(validated["claim"]):
                    errors.append(f"result claim drift for {note_id}")
                entry_strings = scalar_strings(entry)
                quotes = [proof["quote"] for proof in validated["evidence"] if isinstance(proof.get("quote"), str)]
                if not any(any(quote in text for text in entry_strings) for quote in quotes):
                    errors.append(f"result has no verbatim supporting fragment for note {note_id}")
    else:
        warnings.append("result has no standard notes array; per-note semantics need manual verification")
    state = "invalid" if errors else "checked_with_warnings" if warnings else "checked"
    print(json.dumps({"status": state, "errors": errors[:60], "error_count": len(errors), "warnings": warnings}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Annotation extraction, structured notes, explainable links and retrieval")
    subparsers = parser.add_subparsers(dest="command", required=True)
    extract = subparsers.add_parser("extract")
    extract.add_argument("--annotations", required=True)
    extract.add_argument("--root", required=True)
    extract.add_argument("--out", required=True)
    extract.add_argument("--case")
    extract.set_defaults(func=command_extract)
    build = subparsers.add_parser("build")
    build.add_argument("--inventory", required=True)
    build.add_argument("--notes", required=True)
    build.add_argument("--out", required=True)
    build.set_defaults(func=command_build)
    search = subparsers.add_parser("search")
    search.add_argument("--store", required=True)
    search.add_argument("--query", required=True)
    search.add_argument("--topk", type=int, default=5)
    search.set_defaults(func=command_search)
    check = subparsers.add_parser("check")
    check.add_argument("--inventory", required=True)
    check.add_argument("--store", required=True)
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
