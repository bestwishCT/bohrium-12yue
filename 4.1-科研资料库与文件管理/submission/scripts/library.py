#!/usr/bin/env python3
"""Research file library ingestion, versioning and archiving with auditable evidence.

Python 3.9+ standard library only. Deterministic: no timestamps, no network.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

ACTIONS = {"ingest", "duplicate", "skip"}
METADATA_SOURCES = {"filename", "content", "sidecar", "manual", "missing"}
LOG_STATUSES = {"copied", "already_present", "duplicate_recorded", "skipped", "failed"}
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


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def normalized_stem(name):
    stem = Path(name).stem
    stem = VERSION_SUFFIX.sub("", stem)
    stem = re.sub(r"[\s_\-]+$", "", stem)
    return stem.casefold()


def walk_files(root):
    """Deterministic sorted walk; yields (relpath, error_or_None)."""
    root = Path(root)
    errors = []

    def onerror(error):
        failed = getattr(error, "filename", "") or ""
        rel = os.path.relpath(failed, root) if failed else "."
        errors.append((rel, f"walk error: {error.__class__.__name__}"))

    found = []
    for current, dirs, files in os.walk(root, onerror=onerror, followlinks=False):
        dirs.sort()
        for name in sorted(files):
            full = Path(current) / name
            rel = full.relative_to(root).as_posix()
            if full.is_symlink():
                found.append((rel, "symlink not followed"))
            else:
                found.append((rel, None))
    found.sort()
    errors.sort()
    return found, errors


def command_scan(args):
    root = Path(args.root)
    if not root.is_dir():
        raise ValueError(f"--root is not a directory: {root}")
    if args.max_bytes <= 0:
        raise ValueError("--max-bytes must be > 0")
    found, walk_errors = walk_files(root)
    files = []
    for index, (rel, walk_error) in enumerate(found, 1):
        full = root / rel
        entry = {
            "file_id": f"F{index:03d}",
            "relpath": rel,
            "size": None,
            "sha256": None,
            "mtime": None,
            "readable": False,
            "error": walk_error or "",
            "duplicate_group_id": "",
            "version_candidate_group": "",
        }
        if walk_error is None:
            try:
                stat = full.stat()
                entry["size"] = stat.st_size
                entry["mtime"] = int(stat.st_mtime)
                if stat.st_size > args.max_bytes:
                    entry["error"] = "exceeds max-bytes limit"
                else:
                    entry["sha256"] = sha256_file(full)
                    entry["readable"] = True
            except OSError as error:
                entry["error"] = f"{error.__class__.__name__}: {error.strerror or error}"
        files.append(entry)
    by_hash = defaultdict(list)
    by_stem = defaultdict(list)
    for entry in files:
        if entry["readable"]:
            by_hash[entry["sha256"]].append(entry)
            by_stem[normalized_stem(entry["relpath"])].append(entry)
    for number, group in enumerate(sorted((g for g in by_hash.values() if len(g) > 1), key=lambda g: g[0]["relpath"]), 1):
        for entry in group:
            entry["duplicate_group_id"] = f"D{number:03d}"
    for number, group in enumerate(sorted((g for g in by_stem.values() if len(g) > 1), key=lambda g: g[0]["relpath"]), 1):
        if len({entry["sha256"] for entry in group}) > 1:
            for entry in group:
                entry["version_candidate_group"] = f"V{number:03d}"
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
        "scan_verified": False,
        "file_count": len(files),
        "walk_errors": [{"relpath": rel, "error": err} for rel, err in walk_errors],
        "files": files,
    }
    write_json(Path(args.out) / "inventory.json", payload)
    print(json.dumps({
        "status": "scanned",
        "requires_scan_verification": True,
        "case_id": case_id,
        "file_count": len(files),
        "unreadable_count": sum(not entry["readable"] for entry in files),
        "duplicate_groups": len({e["duplicate_group_id"] for e in files if e["duplicate_group_id"]}),
        "version_candidate_groups": len({e["version_candidate_group"] for e in files if e["version_candidate_group"]}),
        "inventory": str(Path(args.out) / "inventory.json"),
    }, ensure_ascii=False))


def safe_target_path(value):
    if not isinstance(value, str) or not value.strip():
        return None
    if value.startswith("/") or "\\" in value or re.match(r"^[A-Za-z]:", value):
        return None
    parts = value.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return None
    return "/".join(parts)


def validate_plan(inventory, plan, dest):
    errors = []
    by_id = {entry["file_id"]: entry for entry in inventory["files"]}
    entries = plan.get("files") if isinstance(plan, dict) else None
    if not isinstance(entries, list):
        return ["plan must be an object with a files array"], {}
    seen = {}
    targets = {}
    for position, item in enumerate(entries, 1):
        if not isinstance(item, dict):
            errors.append(f"plan #{position}: not an object")
            continue
        file_id = clean_text(item.get("file_id"))
        if file_id not in by_id:
            errors.append(f"plan #{position}: unknown file_id {file_id!r}")
            continue
        if file_id in seen:
            errors.append(f"{file_id}: duplicate plan entry")
            continue
        seen[file_id] = item
        record = by_id[file_id]
        action = item.get("action")
        if action not in ACTIONS:
            errors.append(f"{file_id}: invalid action")
            continue
        if not record["readable"] and action != "skip":
            errors.append(f"{file_id}: unreadable file must be skipped with a reason, not {action}")
        if action == "ingest":
            target = safe_target_path(item.get("target_path"))
            if target is None:
                errors.append(f"{file_id}: target_path must be a relative path inside the library without '..', absolute or backslash components")
            else:
                if target in targets:
                    errors.append(f"{file_id}: target_path collision with {targets[target]}: {target}")
                else:
                    targets[target] = file_id
                existing = Path(dest) / target
                if existing.exists():
                    try:
                        if sha256_file(existing) != record["sha256"]:
                            errors.append(f"{file_id}: destination exists with different content; refusing to overwrite {target}")
                    except OSError as error:
                        errors.append(f"{file_id}: cannot inspect existing destination {target}: {error}")
        if action == "duplicate":
            canonical = clean_text(item.get("canonical_file_id"))
            if canonical not in by_id:
                errors.append(f"{file_id}: canonical_file_id must reference an inventory file")
            elif canonical == file_id:
                errors.append(f"{file_id}: duplicate cannot be its own canonical")
            elif not record["readable"] or by_id[canonical]["sha256"] != record["sha256"]:
                errors.append(f"{file_id}: duplicate requires identical content hash with canonical")
        if action == "skip" and not clean_text(item.get("skip_reason")):
            errors.append(f"{file_id}: skip requires a nonempty skip_reason")
        version_of = item.get("version_of")
        if version_of not in (None, ""):
            version_of = clean_text(version_of)
            if version_of not in by_id:
                errors.append(f"{file_id}: version_of must reference an inventory file")
            elif version_of == file_id:
                errors.append(f"{file_id}: version_of cannot point to itself")
            elif record["readable"] and by_id[version_of]["readable"] and by_id[version_of]["sha256"] == record["sha256"]:
                errors.append(f"{file_id}: identical content is a duplicate, not a version; use action=duplicate")
            if not clean_text(item.get("version_note")):
                errors.append(f"{file_id}: version_of requires a version_note describing what changed")
        metadata = item.get("metadata", {})
        if not isinstance(metadata, dict):
            errors.append(f"{file_id}: metadata must be an object")
            continue
        for field, meta in metadata.items():
            if not isinstance(meta, dict) or meta.get("source") not in METADATA_SOURCES:
                errors.append(f"{file_id}: metadata.{field} needs source in {sorted(METADATA_SOURCES)}")
                continue
            source = meta["source"]
            evidence = meta.get("evidence")
            value = meta.get("value")
            if source == "missing":
                if value is not None:
                    errors.append(f"{file_id}: metadata.{field} source=missing requires value null; do not invent values")
                continue
            if not isinstance(value, str) or not value.strip():
                errors.append(f"{file_id}: metadata.{field} requires a nonempty string value")
            if not isinstance(evidence, str) or not evidence.strip():
                errors.append(f"{file_id}: metadata.{field} requires nonempty evidence for source={source}")
            elif source == "filename" and evidence not in record["relpath"]:
                errors.append(f"{file_id}: metadata.{field} filename evidence not found verbatim in {record['relpath']!r}")
    missing = sorted(set(by_id) - set(seen))
    if missing:
        errors.append("missing plan entries: " + ", ".join(missing))
    # cycle detection over version_of chains
    for file_id, item in seen.items():
        chain = [file_id]
        current = clean_text(item.get("version_of"))
        while current and current in seen:
            if current in chain:
                errors.append(f"{file_id}: version_of cycle: {' -> '.join(chain + [current])}")
                break
            chain.append(current)
            current = clean_text(seen[current].get("version_of"))
    # duplicates must point at an ingested canonical so content is preserved
    for file_id, item in seen.items():
        if item.get("action") == "duplicate":
            canonical = clean_text(item.get("canonical_file_id"))
            if canonical in seen and seen[canonical].get("action") != "ingest":
                errors.append(f"{file_id}: canonical {canonical} must be ingested so duplicate content stays in the library")
    return errors, seen


def command_apply(args):
    inventory = read_json(args.inventory)
    if inventory.get("scan_verified") is not True:
        print(json.dumps({"status": "invalid", "errors": ["scan_verified must be true after comparing every inventory entry with the actual input tree"]}, ensure_ascii=False))
        raise SystemExit(1)
    plan = read_json(args.plan)
    dest = Path(args.dest)
    errors, entries = validate_plan(inventory, plan, dest)
    if errors:
        print(json.dumps({"status": "invalid", "error_count": len(errors), "errors": errors[:30]}, ensure_ascii=False, indent=2))
        raise SystemExit(1)
    root = Path(inventory["root"])
    by_id = {entry["file_id"]: entry for entry in inventory["files"]}
    log_entries = []
    for file_id in sorted(entries):
        item = entries[file_id]
        record = by_id[file_id]
        action = item["action"]
        log = {
            "file_id": file_id,
            "action": action,
            "source": record["relpath"],
            "target": item.get("target_path") if action == "ingest" else None,
            "sha256_expected": record["sha256"],
            "sha256_after": None,
            "status": "failed",
            "error": "",
            "version_of": clean_text(item.get("version_of")) or None,
            "canonical_file_id": clean_text(item.get("canonical_file_id")) or None,
        }
        if action == "skip":
            log["status"] = "skipped"
            log["error"] = clean_text(item.get("skip_reason"))
        elif action == "duplicate":
            log["status"] = "duplicate_recorded"
            log["sha256_after"] = record["sha256"]
        else:
            source = root / record["relpath"]
            target = dest / item["target_path"]
            try:
                if target.exists():
                    after = sha256_file(target)
                    log["sha256_after"] = after
                    log["status"] = "already_present" if after == record["sha256"] else "failed"
                    if after != record["sha256"]:
                        log["error"] = "destination changed between validation and copy; refusing to overwrite"
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
                    after = sha256_file(target)
                    log["sha256_after"] = after
                    if after == record["sha256"]:
                        log["status"] = "copied"
                    else:
                        log["error"] = "post-copy hash mismatch; corrupted copy removed"
                        target.unlink()
            except OSError as error:
                log["error"] = f"{error.__class__.__name__}: {error.strerror or error}"
        log_entries.append(log)
    summary = {
        "input_count": inventory["file_count"],
        "logged_count": len(log_entries),
        "copied": sum(e["status"] == "copied" for e in log_entries),
        "already_present": sum(e["status"] == "already_present" for e in log_entries),
        "duplicate_recorded": sum(e["status"] == "duplicate_recorded" for e in log_entries),
        "skipped": sum(e["status"] == "skipped" for e in log_entries),
        "failed": sum(e["status"] == "failed" for e in log_entries),
    }
    payload = {
        "case_id": inventory.get("case_id", ""),
        "dest": str(dest),
        "plan_sha256": sha256_bytes(Path(args.plan).read_bytes()),
        "status": "complete" if summary["failed"] == 0 else "partial",
        "summary": summary,
        "entries": log_entries,
    }
    write_json(args.out, payload)
    print(json.dumps({"status": "ok" if summary["failed"] == 0 else "partial", "summary": summary, "log": args.out}, ensure_ascii=False))


def command_manifest(args):
    root = Path(args.root)
    if not root.is_dir():
        raise ValueError(f"--root is not a directory: {root}")
    found, walk_errors = walk_files(root)
    files = []
    for rel, error in found:
        if error:
            continue
        full = root / rel
        files.append({"relpath": rel, "size": full.stat().st_size, "sha256": sha256_file(full)})
    payload = {
        "root": str(root),
        "file_count": len(files),
        "total_bytes": sum(entry["size"] for entry in files),
        "walk_errors": [{"relpath": rel, "error": err} for rel, err in walk_errors],
        "files": files,
    }
    write_json(args.out, payload)
    print(json.dumps({"status": "ok", "file_count": len(files), "total_bytes": payload["total_bytes"], "manifest": args.out}, ensure_ascii=False))


def command_verify(args):
    manifest = read_json(args.manifest)
    root = Path(args.root)
    expected = {entry["relpath"]: entry for entry in manifest["files"]}
    found, _ = walk_files(root)
    actual = {rel for rel, error in found if not error}
    missing, mismatch = [], []
    for rel in sorted(expected):
        full = root / rel
        if rel not in actual:
            missing.append(rel)
            continue
        try:
            if sha256_file(full) != expected[rel]["sha256"]:
                mismatch.append(rel)
        except OSError:
            mismatch.append(rel)
    extra = sorted(actual - set(expected))
    ok = not missing and not mismatch
    print(json.dumps({
        "status": "ok" if ok else "invalid",
        "checked": len(expected),
        "missing": missing,
        "hash_mismatch": mismatch,
        "extra_files_warning": extra,
    }, ensure_ascii=False, indent=2))
    if not ok:
        raise SystemExit(1)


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
    log = read_json(args.log)
    result = read_json(args.result)
    errors, warnings = [], []
    if inventory.get("scan_verified") is not True:
        errors.append("scan has not been explicitly verified against the input tree")
    by_id = {entry["file_id"]: entry for entry in inventory["files"]}
    entries = log.get("entries")
    if not isinstance(entries, list):
        errors.append("log must contain an entries array")
        entries = []
    logged = {}
    for entry in entries:
        if not isinstance(entry, dict):
            errors.append("log entry is not an object")
            continue
        file_id = clean_text(entry.get("file_id"))
        if file_id not in by_id:
            errors.append(f"log references unknown file_id {file_id!r}")
            continue
        if file_id in logged:
            errors.append(f"log has duplicate entry for {file_id}")
            continue
        logged[file_id] = entry
        if entry.get("status") not in LOG_STATUSES:
            errors.append(f"{file_id}: invalid log status")
        if entry.get("status") in {"copied", "already_present"}:
            target = Path(log.get("dest", "")) / clean_text(entry.get("target"))
            try:
                if sha256_file(target) != by_id[file_id]["sha256"]:
                    errors.append(f"{file_id}: library copy hash does not match source hash")
            except OSError:
                errors.append(f"{file_id}: library copy missing or unreadable at {entry.get('target')!r}")
        if entry.get("status") == "failed" and not clean_text(entry.get("error")):
            errors.append(f"{file_id}: failed entry requires an error description")
        if entry.get("status") == "skipped" and not clean_text(entry.get("error")):
            errors.append(f"{file_id}: skipped entry requires the skip reason")
    missing = sorted(set(by_id) - set(logged))
    if missing:
        errors.append("log does not cover: " + ", ".join(missing))
    failed = sum(entry.get("status") == "failed" for entry in logged.values())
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
        errors.append(f"result claims complete but the operation log has {failed} failed entries")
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
    for entry in inventory["files"]:
        if entry["file_id"] not in result_strings and entry["relpath"] not in result_strings:
            errors.append(f"result.json has no traceable identifier for {entry['file_id']} ({entry['relpath']})")
    state = "invalid" if errors else "checked_with_warnings" if warnings else "checked"
    print(json.dumps({"status": state, "errors": errors[:60], "error_count": len(errors), "warnings": warnings}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Auditable research file ingestion, versioning and archiving")
    subparsers = parser.add_subparsers(dest="command", required=True)
    scan = subparsers.add_parser("scan")
    scan.add_argument("--root", required=True)
    scan.add_argument("--out", required=True)
    scan.add_argument("--case")
    scan.add_argument("--max-bytes", type=int, default=256 * 1024 * 1024)
    scan.set_defaults(func=command_scan)
    apply_cmd = subparsers.add_parser("apply")
    apply_cmd.add_argument("--inventory", required=True)
    apply_cmd.add_argument("--plan", required=True)
    apply_cmd.add_argument("--dest", required=True)
    apply_cmd.add_argument("--out", required=True)
    apply_cmd.set_defaults(func=command_apply)
    manifest = subparsers.add_parser("manifest")
    manifest.add_argument("--root", required=True)
    manifest.add_argument("--out", required=True)
    manifest.set_defaults(func=command_manifest)
    verify = subparsers.add_parser("verify")
    verify.add_argument("--manifest", required=True)
    verify.add_argument("--root", required=True)
    verify.set_defaults(func=command_verify)
    check = subparsers.add_parser("check")
    check.add_argument("--inventory", required=True)
    check.add_argument("--log", required=True)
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
