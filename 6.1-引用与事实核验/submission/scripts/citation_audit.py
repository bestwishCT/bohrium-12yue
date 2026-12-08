#!/usr/bin/env python3
"""Evidence-bound citation and fact audit for a manuscript snapshot.

Subcommands:
  extract  Build a section/citation/reference inventory plus a findings template.
  audit    Adjudicate every citation instance, six-category coverage and numeric
           lint flags; reject fabricated quotes and unsupported error assertions.
  check    Final gate over the delivered result.json against the validated audit.

Python 3.9+ standard library only. Deterministic, offline.
"""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

CATEGORIES = (
    "fact_verification",
    "citation_support",
    "method_design",
    "statistical_reporting",
    "argument_chain",
    "academic_norms",
)
STATUSES = {"issue", "needs_recheck", "pass", "unchecked"}
VERDICTS = {"error", "insufficient_evidence", "convention_issue", "suggestion", "none"}
SEVERITIES = {"critical", "major", "minor", "info"}
SUPPORT_LEVELS = {"fully_supported", "partially_supported", "not_supported", "cannot_determine"}
LINT_DISPOSITIONS = {"confirmed", "dismissed", "needs_recheck"}

MATERIAL_KEYS = ("manuscript", "paper", "sections", "full_text", "fulltext", "text", "body", "材料", "正文", "稿件")
TEXT_KEYS = ("text", "content", "body", "paragraphs", "正文", "内容")
TITLE_KEYS = ("title", "section", "name", "heading", "章节", "标题")
ID_KEYS = ("section_id", "id", "key", "label")
REF_LIST_KEYS = ("references", "cited_sources", "sources", "bibliography", "参考文献", "引用列表")
REF_TEXT_KEYS = ("full_text", "fulltext", "source_text", "excerpt", "abstract", "text", "原文", "摘录")
REF_ENTRY_KEYS = ("entry", "citation", "reference", "title", "raw", "条目")
REF_ID_KEYS = ("ref_id", "id", "key", "label", "number")

NUMERIC_LINT_LABELS = (
    ("sample_size", r"(?:样本量|样本数|入组|共纳入|样本)\s*(?:为|是|共)?\s*(\d+)"),
    ("sample_size", r"\bn\s*=\s*(\d+)"),
    ("sample_size", r"(\d+)\s*(?:名|例|位|只|头|份)(?:患者|受试者|参与者|样本|动物|小鼠|大鼠)"),
    ("sample_size", r"\bsample\s+size\s*(?:of|was|=|:)?\s*(\d+)"),
    ("sample_size", r"\b(\d+)\s+(?:patients|participants|subjects|mice|rats)\b"),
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
    if value is None:
        return ""
    if isinstance(value, str):
        return re.sub(r"\s+", " ", value).strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return ""


def norm(value):
    return re.sub(r"\s+", " ", clean_text(value)).casefold()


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
        raise ValueError("--material-path must be a JSON path starting with $")
    current = case
    for match in re.finditer(r"\.([^.[\]]+)|\[(\d+)\]", path):
        key, index = match.groups()
        if key is not None:
            if not isinstance(current, dict) or key not in current:
                raise ValueError(f"material path does not exist: {path}")
            current = current[key]
        else:
            if not isinstance(current, list) or int(index) >= len(current):
                raise ValueError(f"material path does not exist: {path}")
            current = current[int(index)]
    return path, current


def section_records(value):
    """Normalize a material value into (section_id, title, text) triples, or None."""
    if isinstance(value, str):
        if not value.strip():
            return []
        return [("S1", "full_text", value)]
    if isinstance(value, list) and all(isinstance(item, dict) for item in value):
        records = []
        for index, item in enumerate(value, 1):
            text = next((clean_text(item[key]) for key in TEXT_KEYS if isinstance(item.get(key), str) and clean_text(item[key])), "")
            title = next((clean_text(item[key]) for key in TITLE_KEYS if clean_text(item.get(key))), "")
            sid = next((clean_text(item[key]) for key in ID_KEYS if clean_text(item.get(key))), "") or f"S{index}"
            if text:
                records.append((sid, title or sid, text))
        return records
    if isinstance(value, dict) and value and all(isinstance(child, str) for child in value.values()):
        return [(clean_text(key), clean_text(key), clean_text(child)) for key, child in value.items()]
    return None


def material_score(path, value, records):
    lowered = path.casefold()
    hints = ("manuscript", "paper", "section", "full_text", "fulltext", "body", "正文", "稿件", "材料")
    hint = 2 if any(h in lowered for h in hints) else 0
    structured = 1 if isinstance(value, (list, dict)) else 0
    chars = sum(len(text) for _, _, text in records)
    return chars + hint * 1000 + structured * 500


def locate_material(case):
    choices = []
    excluded = ("reference", "bibliography", "source_text", "excerpt", "abstract", "task", "instruction", "prompt", "output_contract", "case_id", "参考文献")
    for path, value in iter_nodes(case):
        lowered = path.casefold()
        if any(token in lowered for token in excluded):
            continue
        if isinstance(value, str) and len(value.strip()) < 40 and path.rsplit(".", 1)[-1].casefold() not in MATERIAL_KEYS:
            continue
        records = section_records(value)
        if records is None:
            continue
        if not records:
            if path.rsplit(".", 1)[-1].casefold() in MATERIAL_KEYS:
                choices.append((0, path, []))
            continue
        choices.append((material_score(path, value, records), path, records))
    if not choices:
        raise ValueError("Cannot locate manuscript material; rerun extract with --material-path JSON path")
    _, path, records = max(choices, key=lambda item: (item[0], -len(item[1])))
    return path, records


def locate_references(case):
    best = None
    for path, value in iter_nodes(case):
        if not isinstance(value, list) or not value:
            continue
        if not all(isinstance(item, dict) for item in value):
            continue
        if path.rsplit(".", 1)[-1].casefold() not in REF_LIST_KEYS:
            continue
        entries = []
        for index, item in enumerate(value, 1):
            ref_id = next((clean_text(item[key]) for key in REF_ID_KEYS if clean_text(item.get(key))), "") or str(index)
            entry = next((clean_text(item[key]) for key in REF_ENTRY_KEYS if clean_text(item.get(key))), "")
            source_text = next((clean_text(item[key]) for key in REF_TEXT_KEYS if isinstance(item.get(key), str) and clean_text(item[key])), "")
            entries.append({
                "ref_id": ref_id,
                "entry": entry,
                "source_text": source_text,
                "source_text_available": bool(source_text),
                "source_path": f"{path}[{index - 1}]",
            })
        if entries:
            score = len(entries) + (2 if path.casefold().endswith("references") else 0)
            if best is None or score > best[0]:
                best = (score, path, entries)
    return (best[1], best[2]) if best else ("", [])


def split_sentences(text):
    parts = re.split(r"(?<=[.!?。！？])(?:\s+|(?=[^\s\d.]))", text)
    return [part for part in parts if part.strip()]


def citation_instances(sections):
    """Deterministic numeric citation markers like [1], [2,3], [4-6]."""
    instances = []
    for section_id, title, text in sections:
        for sentence_index, sentence in enumerate(split_sentences(text), 1):
            for match in re.finditer(r"\[(\d+(?:\s*[,，]\s*\d+|\s*[-–]\s*\d+)*)\]", sentence):
                keys = []
                for token in re.split(r"[,，]", match.group(1)):
                    token = token.strip()
                    range_match = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", token)
                    if range_match:
                        start, end = int(range_match.group(1)), int(range_match.group(2))
                        if 0 < end - start < 50:
                            keys.extend(str(number) for number in range(start, end + 1))
                        else:
                            keys.append(token)
                    elif token.isdigit():
                        keys.append(token)
                for key in keys:
                    instances.append({
                        "citation_id": f"C{len(instances) + 1:03d}",
                        "section_id": section_id,
                        "section_title": title,
                        "sentence_index": sentence_index,
                        "locator": f"{section_id}#sent{sentence_index}",
                        "claim_quote": sentence.strip(),
                        "ref_key": key,
                    })
    return instances


def numeric_lint(sections):
    groups = defaultdict(list)
    for section_id, title, text in sections:
        for label, pattern in NUMERIC_LINT_LABELS:
            for match in re.finditer(pattern, text, re.IGNORECASE):
                groups[label].append({
                    "value": match.group(1),
                    "section_id": section_id,
                    "quote": match.group(0),
                })
    flags = []
    for label in sorted(groups):
        values = groups[label]
        distinct = sorted({item["value"] for item in values})
        if len(distinct) > 1:
            flags.append({
                "lint_id": f"L{len(flags) + 1:03d}",
                "kind": "numeric_inconsistency",
                "label": label,
                "values": distinct,
                "occurrences": values,
            })
    return flags


def command_extract(args):
    case = read_json(args.case)
    if not isinstance(case, dict):
        raise ValueError("case.json must be a JSON object")
    if args.material_path:
        source_path, value = resolve_path(case, args.material_path)
        records = section_records(value)
        if records is None:
            raise ValueError("--material-path must identify a string, a section list or a section->text map")
    else:
        source_path, records = locate_material(case)
    sections = [
        {"section_id": sid, "title": title, "text": text, "char_count": len(text), "sentence_count": len(split_sentences(text))}
        for sid, title, text in records
    ]
    ref_path, references = locate_references(case)
    citations = citation_instances(records)
    lint = numeric_lint(records)
    case_id = clean_text(case.get("case_id")) or clean_text(case.get("id"))
    inventory = {
        "case_id": case_id,
        "material_source_path": source_path,
        "material_selection_verified": False,
        "reference_source_path": ref_path,
        "output_contract": case.get("output_contract"),
        "sections": sections,
        "references": references,
        "citation_instances": citations,
        "lint_flags": lint,
    }
    findings = []
    for instance in citations:
        findings.append({
            "finding_id": f"F-{instance['citation_id']}",
            "category": "citation_support",
            "citation_id": instance["citation_id"],
            "status": "unchecked",
            "verdict": "none",
            "severity": "info",
            "severity_basis": "",
            "location": {"section_id": instance["section_id"], "locator": instance["locator"], "quote": instance["claim_quote"]},
            "evidence": [],
            "basis": "",
            "suggestion": "",
            "citation_support": {
                "ref_key": instance["ref_key"],
                "support_level": "cannot_determine",
                "source_quote": "",
                "missing_info": "",
            },
            "missing_info": "",
        })
    coverage = [
        {"category": category, "checked": False, "note": "", "finding_ids": []}
        for category in CATEGORIES
    ]
    lint_dispositions = [
        {"lint_id": flag["lint_id"], "disposition": "needs_recheck", "rationale": "", "linked_findings": []}
        for flag in lint
    ]
    template = {
        "findings": findings,
        "coverage": coverage,
        "lint_dispositions": lint_dispositions,
        "notes": "Template generated by extract; replace every placeholder with evidence-based adjudication. Not a deliverable answer.",
    }
    write_json(args.out + "/inventory.json", inventory)
    write_json(args.out + "/findings.template.json", template)
    print(json.dumps({
        "status": "extracted",
        "case_id": case_id,
        "material_source_path": source_path,
        "section_count": len(sections),
        "reference_count": len(references),
        "citation_instance_count": len(citations),
        "lint_flag_count": len(lint),
        "requires_material_verification": True,
        "inventory": args.out + "/inventory.json",
        "findings_template": args.out + "/findings.template.json",
    }, ensure_ascii=False))


def quote_in_sections(sections_by_id, section_id, quote):
    section = sections_by_id.get(section_id)
    if section is None:
        return False
    return norm(quote) in norm(section["text"])


def validate_findings(inventory, adjudications):
    errors = []
    sections_by_id = {item["section_id"]: item for item in inventory["sections"]}
    references_by_key = {item["ref_id"]: item for item in inventory["references"]}
    citations_by_id = {item["citation_id"]: item for item in inventory["citation_instances"]}
    findings = adjudications.get("findings")
    if not isinstance(findings, list):
        return ["adjudications.findings must be an array"], {}
    seen = set()
    checked = {}
    for position, item in enumerate(findings, 1):
        if not isinstance(item, dict):
            errors.append(f"finding #{position}: not an object")
            continue
        fid = clean_text(item.get("finding_id"))
        if not fid:
            errors.append(f"finding #{position}: finding_id required")
            continue
        if fid in seen:
            errors.append(f"{fid}: duplicate finding_id")
            continue
        seen.add(fid)
        checked[fid] = item
        category = item.get("category")
        if category not in CATEGORIES:
            errors.append(f"{fid}: invalid category {category!r}")
        status = item.get("status")
        if status not in STATUSES:
            errors.append(f"{fid}: invalid status")
            continue
        verdict = item.get("verdict")
        if verdict not in VERDICTS:
            errors.append(f"{fid}: invalid verdict")
        severity = item.get("severity")
        if severity not in SEVERITIES:
            errors.append(f"{fid}: invalid severity")
        if status == "unchecked":
            errors.append(f"{fid}: unchecked finding cannot be delivered; adjudicate it first")
        if status == "pass":
            if verdict != "none" or severity != "info":
                errors.append(f"{fid}: pass finding must have verdict none and severity info")
        elif status == "issue":
            if verdict not in {"error", "convention_issue"}:
                errors.append(f"{fid}: issue requires verdict error or convention_issue")
        elif status == "needs_recheck":
            if verdict not in {"insufficient_evidence", "suggestion"}:
                errors.append(f"{fid}: needs_recheck requires insufficient_evidence or suggestion verdict")
            if not clean_text(item.get("missing_info")):
                errors.append(f"{fid}: needs_recheck requires missing_info describing what must be obtained")
        if status in {"issue", "needs_recheck"} and severity == "critical" and not clean_text(item.get("severity_basis")):
            errors.append(f"{fid}: critical severity requires severity_basis")
        location = item.get("location")
        if not isinstance(location, dict):
            errors.append(f"{fid}: location object required")
        else:
            sid = location.get("section_id")
            quote = location.get("quote")
            if sid not in sections_by_id:
                errors.append(f"{fid}: unknown location.section_id {sid!r}")
            elif not isinstance(quote, str) or not quote.strip():
                errors.append(f"{fid}: empty location.quote")
            elif not quote_in_sections(sections_by_id, sid, quote):
                errors.append(f"{fid}: location.quote not found verbatim in section {sid}")
            if not clean_text(location.get("locator")):
                errors.append(f"{fid}: location.locator required (section#sentN, page/para or table/figure id)")
        evidence = item.get("evidence")
        if status in {"issue", "needs_recheck"}:
            if not clean_text(item.get("basis")):
                errors.append(f"{fid}: basis required for issue/needs_recheck")
            if not clean_text(item.get("suggestion")):
                errors.append(f"{fid}: suggestion required for issue/needs_recheck")
            if not isinstance(evidence, list) or not evidence:
                errors.append(f"{fid}: at least one evidence item required")
            else:
                for index, proof in enumerate(evidence, 1):
                    if not isinstance(proof, dict):
                        errors.append(f"{fid}: evidence #{index} not an object")
                        continue
                    sid = proof.get("section_id")
                    quote = proof.get("quote")
                    if sid not in sections_by_id:
                        errors.append(f"{fid}: evidence #{index} unknown section_id")
                    elif not isinstance(quote, str) or not quote.strip() or not quote_in_sections(sections_by_id, sid, quote):
                        errors.append(f"{fid}: evidence #{index} quote not found verbatim in section {sid}")
        if category == "citation_support":
            instance_id = clean_text(item.get("citation_id"))
            instance = citations_by_id.get(instance_id)
            if instance is None:
                errors.append(f"{fid}: citation_support finding must reference a known citation_id")
                continue
            support = item.get("citation_support")
            if not isinstance(support, dict):
                errors.append(f"{fid}: citation_support object required")
                continue
            ref_key = clean_text(support.get("ref_key"))
            if ref_key != instance["ref_key"]:
                errors.append(f"{fid}: citation_support.ref_key mismatch with inventory instance")
            reference = references_by_key.get(ref_key)
            level = support.get("support_level")
            if level not in SUPPORT_LEVELS:
                errors.append(f"{fid}: invalid support_level")
                continue
            if reference is None:
                if status != "issue":
                    errors.append(f"{fid}: citation marker [{ref_key}] has no reference entry; must be an issue (dangling citation), not pass or recheck")
                elif verdict not in {"error", "convention_issue"}:
                    errors.append(f"{fid}: dangling citation must be an error/convention_issue")
                continue
            if not reference["source_text_available"]:
                if level != "cannot_determine":
                    errors.append(f"{fid}: source text unavailable for [{ref_key}]; support_level must be cannot_determine")
                if status != "needs_recheck":
                    errors.append(f"{fid}: source text unavailable for [{ref_key}]; status must be needs_recheck (待复核), never a definitive verdict")
                if clean_text(support.get("source_quote")):
                    errors.append(f"{fid}: source_quote must be empty when the source text is unavailable")
            else:
                source_quote = support.get("source_quote")
                if level in {"fully_supported", "partially_supported", "not_supported"}:
                    if not isinstance(source_quote, str) or not source_quote.strip():
                        errors.append(f"{fid}: support_level {level} requires a verbatim source_quote from the cited source")
                    elif norm(source_quote) not in norm(reference["source_text"]):
                        errors.append(f"{fid}: source_quote not found verbatim in cited source [{ref_key}]")
                if level == "cannot_determine" and not clean_text(support.get("missing_info")):
                    errors.append(f"{fid}: cannot_determine requires missing_info")
                if status == "pass" and level != "fully_supported":
                    errors.append(f"{fid}: pass requires fully_supported; citation existence is not citation support")
    missing_citations = [cid for cid in citations_by_id if f"F-{cid}" not in seen]
    if missing_citations:
        errors.append("missing citation adjudications: " + ", ".join(sorted(missing_citations)))
    coverage = adjudications.get("coverage")
    if not isinstance(coverage, list):
        errors.append("adjudications.coverage must be an array")
        coverage = []
    coverage_by_category = {}
    for entry in coverage:
        if not isinstance(entry, dict) or entry.get("category") not in CATEGORIES:
            errors.append(f"invalid coverage entry: {entry!r}")
            continue
        category = entry["category"]
        if category in coverage_by_category:
            errors.append(f"duplicate coverage for {category}")
        coverage_by_category[category] = entry
        if not isinstance(entry.get("checked"), bool):
            errors.append(f"coverage {category}: checked must be boolean")
        if not clean_text(entry.get("note")) and not entry.get("finding_ids"):
            errors.append(f"coverage {category}: note or finding_ids required")
        for fid in entry.get("finding_ids", []) or []:
            if fid not in checked:
                errors.append(f"coverage {category}: unknown finding_id {fid}")
        if entry.get("checked") is False and not clean_text(entry.get("note")):
            errors.append(f"coverage {category}: unchecked category requires a reason note")
    for category in CATEGORIES:
        if category not in coverage_by_category:
            errors.append(f"missing coverage category: {category}")
    lint_flags = {flag["lint_id"]: flag for flag in inventory["lint_flags"]}
    dispositions = adjudications.get("lint_dispositions")
    if not isinstance(dispositions, list):
        errors.append("adjudications.lint_dispositions must be an array")
        dispositions = []
    seen_lint = set()
    for entry in dispositions:
        if not isinstance(entry, dict) or entry.get("lint_id") not in lint_flags:
            errors.append(f"invalid lint disposition: {entry!r}")
            continue
        lint_id = entry["lint_id"]
        if lint_id in seen_lint:
            errors.append(f"duplicate lint disposition {lint_id}")
        seen_lint.add(lint_id)
        disposition = entry.get("disposition")
        if disposition not in LINT_DISPOSITIONS:
            errors.append(f"{lint_id}: invalid disposition")
        if not clean_text(entry.get("rationale")):
            errors.append(f"{lint_id}: rationale required")
        for fid in entry.get("linked_findings", []) or []:
            if fid not in checked:
                errors.append(f"{lint_id}: unknown linked finding {fid}")
        if disposition == "confirmed" and not any(
            fid in checked and checked[fid].get("status") == "issue" for fid in entry.get("linked_findings", []) or []
        ):
            errors.append(f"{lint_id}: confirmed lint requires a linked issue finding")
    for lint_id in lint_flags:
        if lint_id not in seen_lint:
            errors.append(f"missing lint disposition: {lint_id}")
    return errors, checked


def command_audit(args):
    inventory = read_json(args.inventory)
    if inventory.get("material_selection_verified") is not True:
        print(json.dumps({"status": "invalid", "errors": ["material_selection_verified must be true after comparing every section and citation instance with the raw input"]}, ensure_ascii=False))
        raise SystemExit(1)
    adjudications = read_json(args.adjudications)
    if not isinstance(adjudications, dict):
        print(json.dumps({"status": "invalid", "errors": ["adjudications must be a JSON object"]}, ensure_ascii=False))
        raise SystemExit(1)
    errors, checked = validate_findings(inventory, adjudications)
    if errors:
        print(json.dumps({"status": "invalid", "error_count": len(errors), "errors": errors[:40]}, ensure_ascii=False, indent=2))
        raise SystemExit(1)
    findings = adjudications["findings"]
    coverage = adjudications["coverage"]
    unchecked_categories = [entry["category"] for entry in coverage if entry.get("checked") is not True]
    summary = {
        "section_count": len(inventory["sections"]),
        "citation_instance_count": len(inventory["citation_instances"]),
        "finding_count": len(findings),
        "issue_count": sum(item["status"] == "issue" for item in findings),
        "needs_recheck_count": sum(item["status"] == "needs_recheck" for item in findings),
        "pass_count": sum(item["status"] == "pass" for item in findings),
        "unchecked_categories": unchecked_categories,
    }
    complete = not unchecked_categories
    audit = {
        "case_id": inventory["case_id"],
        "status": "complete" if complete else "partial",
        "summary": summary,
        "findings": findings,
        "coverage": coverage,
        "lint_dispositions": adjudications["lint_dispositions"],
        "pending_ids": [item["finding_id"] for item in findings if item["status"] == "needs_recheck"],
        "unchecked_categories": unchecked_categories,
    }
    write_json(args.out, audit)
    print(json.dumps({"status": "ok", "audit_status": audit["status"], "summary": summary, "audit_output": args.out}, ensure_ascii=False))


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


def command_check(args):
    inventory = read_json(args.inventory)
    audit = read_json(args.audit)
    result = read_json(args.result)
    errors = []
    warnings = []
    if inventory.get("material_selection_verified") is not True:
        errors.append("material source has not been explicitly verified")
    if not isinstance(audit, dict) or not isinstance(audit.get("findings"), list):
        errors.append("audit must contain a findings array")
        audit = {"findings": [], "coverage": [], "lint_dispositions": [], "case_id": ""}
    audit_errors, checked = validate_findings(inventory, audit)
    errors.extend(f"audit: {message}" for message in audit_errors)
    if audit.get("case_id") != inventory.get("case_id"):
        errors.append("audit case_id does not match input")
    if not isinstance(result, dict):
        errors.append("result.json must be a JSON object")
        result = {}
    if "case_id" not in result:
        errors.append("missing case_id")
    elif inventory.get("case_id") and result["case_id"] != inventory["case_id"]:
        errors.append("case_id does not match input")
    status = clean_text(result.get("status", result.get("run_status")))
    if not status:
        errors.append("missing honest status field")
    elif status.casefold() in {"partial", "incomplete", "failed", "running", "pending"}:
        errors.append("partial or unfinished result cannot pass final delivery check")
    if not any(key in result for key in ("uncertainty", "uncertainties", "limitations", "pending")):
        warnings.append("no recognizable uncertainty/limitations/pending field; confirm output_contract")
    contract = inventory.get("output_contract")
    if isinstance(contract, dict) and any(key in contract for key in ("type", "properties", "required", "items", "$ref", "oneOf", "anyOf", "allOf")):
        validate_schema(result, contract, "$", errors)
    elif isinstance(contract, dict):
        warnings.append("output_contract is not machine-readable JSON Schema; manually verify every original field and nested type")
    else:
        warnings.append("no machine-readable output_contract; manually verify every original required field")
    sections_by_id = {item["section_id"]: item for item in inventory["sections"]}
    audit_by_id = {item["finding_id"]: item for item in audit["findings"] if isinstance(item, dict)}
    result_findings = result.get("findings")
    if isinstance(result_findings, list):
        result_by_id = {}
        for entry in result_findings:
            if isinstance(entry, dict) and clean_text(entry.get("finding_id")):
                result_by_id[clean_text(entry["finding_id"])] = entry
        for fid, item in audit_by_id.items():
            entry = result_by_id.get(fid)
            if entry is None:
                errors.append(f"result.findings missing audit finding {fid}")
                continue
            for field in ("status", "verdict", "severity"):
                if field in entry and entry[field] != item.get(field):
                    errors.append(f"result finding {fid}: {field} differs from validated audit")
            location = entry.get("location") if isinstance(entry.get("location"), dict) else {}
            quote = location.get("quote")
            sid = location.get("section_id")
            if quote and sid in sections_by_id and not quote_in_sections(sections_by_id, sid, quote):
                errors.append(f"result finding {fid}: location quote not verbatim in manuscript")
            if item.get("status") in {"issue", "needs_recheck"}:
                if not clean_text(entry.get("basis")):
                    errors.append(f"result finding {fid}: basis required")
                if not clean_text(entry.get("suggestion")):
                    errors.append(f"result finding {fid}: suggestion required")
        extra = sorted(set(result_by_id) - set(audit_by_id))
        if extra:
            errors.append("result.findings contains ids absent from the validated audit: " + ", ".join(extra))
    else:
        warnings.append("result has no findings array; per-finding semantics need manual verification against the audit")
    result_coverage = result.get("coverage")
    if isinstance(result_coverage, list):
        result_categories = {entry.get("category") for entry in result_coverage if isinstance(entry, dict)}
        for category in CATEGORIES:
            if category not in result_categories:
                errors.append(f"result.coverage missing category {category}")
        audit_checked = {entry["category"]: entry.get("checked") for entry in audit.get("coverage", []) if isinstance(entry, dict)}
        for entry in result_coverage:
            if isinstance(entry, dict) and entry.get("category") in audit_checked:
                if entry.get("checked") != audit_checked[entry["category"]]:
                    errors.append(f"result.coverage {entry['category']}: checked flag differs from audit")
    else:
        warnings.append("result has no coverage array; six-category coverage needs manual verification")
    if status.casefold() == "complete" and audit.get("status") != "complete":
        errors.append("result claims complete but the audit has unchecked categories")
    pending_ids = {item["finding_id"] for item in audit["findings"] if isinstance(item, dict) and item.get("status") == "needs_recheck"}
    result_pending = result.get("pending")
    if isinstance(result_pending, list):
        listed = {clean_text(item) if isinstance(item, str) else clean_text(item.get("finding_id")) for item in result_pending if isinstance(item, (str, dict))}
        if not pending_ids <= listed:
            errors.append("result.pending does not list every needs_recheck finding")
    final_status = "invalid" if errors else "checked_with_warnings" if warnings else "checked"
    print(json.dumps({"status": final_status, "errors": errors[:60], "error_count": len(errors), "warnings": warnings}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Evidence-bound citation and fact audit")
    subparsers = parser.add_subparsers(dest="command", required=True)
    extract = subparsers.add_parser("extract")
    extract.add_argument("--case", required=True)
    extract.add_argument("--out", required=True)
    extract.add_argument("--material-path")
    extract.set_defaults(func=command_extract)
    audit = subparsers.add_parser("audit")
    audit.add_argument("--inventory", required=True)
    audit.add_argument("--adjudications", required=True)
    audit.add_argument("--out", required=True)
    audit.set_defaults(func=command_audit)
    check = subparsers.add_parser("check")
    check.add_argument("--inventory", required=True)
    check.add_argument("--audit", required=True)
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
