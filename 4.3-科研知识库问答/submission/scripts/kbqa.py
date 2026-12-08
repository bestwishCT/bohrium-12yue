#!/usr/bin/env python3
"""Source-linked question answering over a research library.

Every answered claim must carry a verbatim quote from an indexed chunk of an
actual library file; out-of-library questions must be declared insufficient.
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

STATUSES = {"answered", "insufficient_evidence", "conflicting_evidence"}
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


def questions_of(case):
    questions = case.get("questions", [])
    if not isinstance(questions, list):
        raise ValueError("case.questions must be an array")
    normalized = []
    used = set()
    for index, item in enumerate(questions, 1):
        if isinstance(item, str):
            question_id, text = f"Q{index:03d}", item
        elif isinstance(item, dict):
            question_id = clean_text(item.get("question_id") or item.get("id")) or f"Q{index:03d}"
            text = clean_text(item.get("question") or item.get("text"))
        else:
            raise ValueError(f"question #{index} must be a string or object")
        if question_id in used:
            raise ValueError(f"duplicate question_id {question_id!r}")
        used.add(question_id)
        if not text:
            raise ValueError(f"question {question_id} has empty text")
        normalized.append({"question_id": question_id, "question": text})
    return normalized


def command_index(args):
    root = Path(args.root)
    if not root.is_dir():
        raise ValueError(f"--root is not a directory: {root}")
    files, chunks = [], []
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
        entry = {"relpath": rel, "sha256": None, "readable": False, "error": "", "duplicate_of": "", "version_candidate_group": "", "chunk_count": 0}
        text = None
        try:
            entry["sha256"] = sha256_file(full)
            text = full.read_text(encoding="utf-8")
            entry["readable"] = True
        except UnicodeDecodeError:
            entry["error"] = "not UTF-8 text; no text layer extracted"
        except OSError as error:
            entry["error"] = f"{error.__class__.__name__}: {error.strerror or error}"
        if text is not None:
            paragraph_index = 0
            line_cursor = 1
            for block in re.split(r"\n[ \t]*\n", text):
                line_count = block.count("\n") + 1
                if block.strip():
                    paragraph_index += 1
                    chunks.append({
                        "chunk_id": f"{rel}#p{paragraph_index:03d}",
                        "file": rel,
                        "paragraph_index": paragraph_index,
                        "line_start": line_cursor,
                        "line_end": line_cursor + line_count - 1,
                        "text": block.strip("\n"),
                    })
                line_cursor += line_count + 1
            entry["chunk_count"] = paragraph_index
        files.append(entry)
    by_hash = defaultdict(list)
    by_stem = defaultdict(list)
    for entry in files:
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
    case_id, contract, questions = "", None, []
    if args.case:
        case = read_json(args.case)
        if isinstance(case, dict):
            case_id = clean_text(case.get("case_id")) or clean_text(case.get("id"))
            contract = case.get("output_contract")
            questions = questions_of(case)
    payload = {
        "root": str(root),
        "case_id": case_id,
        "output_contract": contract,
        "questions": questions,
        "index_verified": False,
        "file_count": len(files),
        "chunk_count": len(chunks),
        "walk_errors": sorted(walk_errors, key=lambda item: item["relpath"]),
        "files": files,
        "chunks": chunks,
    }
    write_json(Path(args.out) / "index.json", payload)
    print(json.dumps({
        "status": "indexed",
        "requires_index_verification": True,
        "case_id": case_id,
        "file_count": len(files),
        "chunk_count": len(chunks),
        "question_count": len(questions),
        "unreadable_count": sum(not entry["readable"] for entry in files),
        "duplicate_copies": sum(bool(entry["duplicate_of"]) for entry in files),
        "index": str(Path(args.out) / "index.json"),
    }, ensure_ascii=False))


def command_retrieve(args):
    index = read_json(args.index)
    if args.topk <= 0:
        raise ValueError("--topk must be > 0")
    query_tokens = tokens_of(args.query)
    if not query_tokens:
        print(json.dumps({"status": "ok", "query": args.query, "hits": [], "note": "query has no indexable tokens"}, ensure_ascii=False))
        return
    duplicates = {entry["relpath"] for entry in index["files"] if entry["duplicate_of"]}
    hits = []
    for chunk in index["chunks"]:
        if chunk["file"] in duplicates:
            continue
        overlap = query_tokens & tokens_of(chunk["text"])
        if overlap:
            hits.append({
                "chunk_id": chunk["chunk_id"],
                "file": chunk["file"],
                "paragraph_index": chunk["paragraph_index"],
                "line_start": chunk["line_start"],
                "line_end": chunk["line_end"],
                "score": len(overlap),
                "matched_tokens": sorted(overlap),
                "text": chunk["text"],
            })
    hits.sort(key=lambda hit: (-hit["score"], hit["chunk_id"]))
    hits = hits[:args.topk]
    print(json.dumps({
        "status": "ok",
        "query": args.query,
        "searched_chunks": sum(chunk["file"] not in duplicates for chunk in index["chunks"]),
        "excluded_duplicate_files": sorted(duplicates),
        "hits": hits,
    }, ensure_ascii=False, indent=2))


def validate_answers(index, answers):
    errors = []
    files = {entry["relpath"]: entry for entry in index["files"]}
    chunks = {chunk["chunk_id"]: chunk for chunk in index["chunks"]}
    questions = {item["question_id"]: item for item in index["questions"]}
    root = Path(index["root"])
    entries = answers.get("answers") if isinstance(answers, dict) else None
    if not isinstance(entries, list):
        return ["answers must be an object with an answers array"], {}
    seen = {}
    hash_cache = {}
    for position, item in enumerate(entries, 1):
        if not isinstance(item, dict):
            errors.append(f"answer #{position}: not an object")
            continue
        question_id = clean_text(item.get("question_id"))
        if question_id not in questions:
            errors.append(f"answer #{position}: unknown question_id {question_id!r}")
            continue
        if question_id in seen:
            errors.append(f"{question_id}: duplicate answer")
            continue
        seen[question_id] = item
        status = item.get("status")
        if status not in STATUSES:
            errors.append(f"{question_id}: invalid status")
            continue
        if not clean_text(item.get("answer")):
            errors.append(f"{question_id}: answer text required (state the finding or what is missing)")
        claims = item.get("claims")
        if not isinstance(claims, list):
            errors.append(f"{question_id}: claims must be an array")
            claims = []
        cited_files = set()
        if status == "insufficient_evidence":
            if claims:
                errors.append(f"{question_id}: insufficient_evidence must not carry claims or citations; do not fabricate support")
            missing = item.get("missing")
            if not isinstance(missing, list) or not any(clean_text(m) for m in missing):
                errors.append(f"{question_id}: insufficient_evidence requires a nonempty missing list explaining what the library lacks")
        else:
            if not claims:
                errors.append(f"{question_id}: {status} requires at least one claim with verbatim in-library citations")
        for number, claim in enumerate(claims, 1):
            if not isinstance(claim, dict) or not clean_text(claim.get("claim")):
                errors.append(f"{question_id}: claim #{number} needs nonempty claim text")
                continue
            citations = claim.get("citations")
            if not isinstance(citations, list) or not citations:
                errors.append(f"{question_id}: claim #{number} requires at least one citation")
                continue
            for citation_index, citation in enumerate(citations, 1):
                label = f"{question_id} claim #{number} citation #{citation_index}"
                if not isinstance(citation, dict):
                    errors.append(f"{label}: not an object")
                    continue
                rel = clean_text(citation.get("file"))
                chunk_id = clean_text(citation.get("chunk_id"))
                quote = citation.get("quote")
                if rel not in files:
                    errors.append(f"{label}: file {rel!r} is not in the library index; out-of-library sources are forbidden")
                    continue
                entry = files[rel]
                if not entry["readable"]:
                    errors.append(f"{label}: file {rel!r} is unreadable ({entry['error']}); it cannot support a claim")
                    continue
                if entry["duplicate_of"]:
                    errors.append(f"{label}: cite the canonical copy {entry['duplicate_of']!r} instead of duplicate {rel!r}")
                    continue
                if rel not in hash_cache:
                    try:
                        hash_cache[rel] = sha256_file(root / rel)
                    except OSError:
                        hash_cache[rel] = None
                if hash_cache[rel] != entry["sha256"]:
                    errors.append(f"{label}: library file {rel!r} changed or vanished since indexing; re-index before answering")
                    continue
                if chunk_id not in chunks or chunks[chunk_id]["file"] != rel:
                    errors.append(f"{label}: chunk_id {chunk_id!r} does not exist in file {rel!r}")
                    continue
                if not isinstance(quote, str) or not quote.strip():
                    errors.append(f"{label}: empty quote")
                    continue
                if quote not in chunks[chunk_id]["text"]:
                    errors.append(f"{label}: quote not found verbatim in chunk {chunk_id}; paraphrase or fabrication is not evidence")
                    continue
                cited_files.add(rel)
        if status == "conflicting_evidence":
            if len(cited_files) < 2:
                errors.append(f"{question_id}: conflicting_evidence requires verbatim citations from at least two distinct library files")
            if not clean_text(item.get("conflict_notes")):
                errors.append(f"{question_id}: conflicting_evidence requires conflict_notes describing the contradiction")
    missing = sorted(set(questions) - set(seen))
    if missing:
        errors.append("missing answers: " + ", ".join(missing))
    return errors, seen


def command_verify(args):
    index = read_json(args.index)
    if index.get("index_verified") is not True:
        print(json.dumps({"status": "invalid", "errors": ["index_verified must be true after comparing the index with the actual library tree"]}, ensure_ascii=False))
        raise SystemExit(1)
    answers = read_json(args.answers)
    errors, _ = validate_answers(index, answers)
    if errors:
        print(json.dumps({"status": "invalid", "error_count": len(errors), "errors": errors[:30]}, ensure_ascii=False, indent=2))
        raise SystemExit(1)
    print(json.dumps({"status": "verified", "answer_count": len(answers["answers"])}, ensure_ascii=False))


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
    index = read_json(args.index)
    answers = read_json(args.answers)
    result = read_json(args.result)
    errors, warnings = [], []
    if index.get("index_verified") is not True:
        errors.append("index has not been explicitly verified against the library tree")
    answer_errors, by_question = validate_answers(index, answers)
    errors.extend(f"answers: {message}" for message in answer_errors)
    if not isinstance(result, dict):
        errors.append("result.json must contain a JSON object")
        result = {}
    if "case_id" not in result:
        errors.append("missing case_id")
    elif index.get("case_id") and result["case_id"] != index["case_id"]:
        errors.append("case_id does not match input")
    status = clean_text(result.get("status", result.get("run_status"))).casefold()
    if not status:
        errors.append("missing honest status field")
    elif status in {"partial", "incomplete", "failed", "running", "pending"}:
        errors.append("partial or unfinished result cannot pass final delivery check")
    if not any(key in result for key in ("uncertainty", "uncertainties", "limitations")):
        warnings.append("no recognizable uncertainty/limitations field; confirm output_contract")
    contract = index.get("output_contract")
    if isinstance(contract, dict) and any(key in contract for key in ("type", "properties", "required", "items", "$ref", "oneOf", "anyOf", "allOf")):
        validate_schema(result, contract, "$", errors)
    elif contract is not None:
        warnings.append("output_contract is not machine-readable JSON Schema; manually verify every original field")
    else:
        warnings.append("no machine-readable output_contract; manually verify every original required field")
    result_strings = set(scalar_strings(result))
    for question in index["questions"]:
        if question["question_id"] not in result_strings:
            errors.append(f"result.json has no traceable identifier for {question['question_id']}")
    if "answers" in result:
        entries = result["answers"]
        if not isinstance(entries, list):
            errors.append("result.answers must be an array")
        else:
            if len(entries) != len(index["questions"]):
                errors.append(f"result.answers covers {len(entries)} of {len(index['questions'])} questions")
            for position, entry in enumerate(entries, 1):
                if not isinstance(entry, dict):
                    errors.append(f"result.answers[{position - 1}] is not an object")
                    continue
                question_id = clean_text(entry.get("question_id"))
                validated = by_question.get(question_id)
                if validated is None:
                    errors.append(f"result.answers[{position - 1}] has unknown question_id {question_id!r}")
                    continue
                if "status" in entry and entry["status"] != validated["status"]:
                    errors.append(f"result status mismatch for {question_id}")
                entry_strings = scalar_strings(entry)
                if validated["status"] in {"answered", "conflicting_evidence"}:
                    verified_citations = {
                        (citation["file"], citation["chunk_id"], citation["quote"])
                        for claim in validated["claims"] for citation in claim["citations"]
                    }
                    quotes = [citation["quote"] for claim in validated["claims"] for citation in claim["citations"]]
                    if not any(any(quote in text for text in entry_strings) for quote in quotes):
                        errors.append(f"result has no verbatim in-library evidence quote for {question_id}")
                    for claim in entry.get("claims", []) if isinstance(entry.get("claims"), list) else []:
                        if not isinstance(claim, dict):
                            continue
                        for citation in claim.get("citations", []) if isinstance(claim.get("citations"), list) else []:
                            if not isinstance(citation, dict):
                                errors.append(f"result citation for {question_id} is not an object")
                                continue
                            key = (clean_text(citation.get("file")), clean_text(citation.get("chunk_id")), citation.get("quote"))
                            if key not in verified_citations:
                                errors.append(f"result citation for {question_id} is not among the verified in-library evidence; tampered or fabricated citation")
                if validated["status"] == "insufficient_evidence" and entry.get("claims"):
                    errors.append(f"result invents claims for insufficient question {question_id}")
    else:
        warnings.append("result has no standard answers array; per-question semantics need manual verification")
    state = "invalid" if errors else "checked_with_warnings" if warnings else "checked"
    print(json.dumps({"status": state, "errors": errors[:60], "error_count": len(errors), "warnings": warnings}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Source-linked QA over a research knowledge library")
    subparsers = parser.add_subparsers(dest="command", required=True)
    index_cmd = subparsers.add_parser("index")
    index_cmd.add_argument("--root", required=True)
    index_cmd.add_argument("--out", required=True)
    index_cmd.add_argument("--case")
    index_cmd.set_defaults(func=command_index)
    retrieve = subparsers.add_parser("retrieve")
    retrieve.add_argument("--index", required=True)
    retrieve.add_argument("--query", required=True)
    retrieve.add_argument("--topk", type=int, default=5)
    retrieve.set_defaults(func=command_retrieve)
    verify = subparsers.add_parser("verify")
    verify.add_argument("--index", required=True)
    verify.add_argument("--answers", required=True)
    verify.set_defaults(func=command_verify)
    check = subparsers.add_parser("check")
    check.add_argument("--index", required=True)
    check.add_argument("--answers", required=True)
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
