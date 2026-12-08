#!/usr/bin/env python3
"""Material-grounded academic paper writing guard.

Subcommands:
  index  --case case.json --out DIR        Build material/reference inventory + manuscript template.
  check  --inventory inv.json --manuscript m.json [--result result.json]
                                          Validate coverage, verbatim evidence, number grounding,
                                          citation support, locked text and honest status.

Python 3.9+ standard library only. Deterministic: same inputs -> same bytes.
"""
import argparse
import json
import re
import sys
from pathlib import Path

PLACEHOLDER_MARKERS = ("待补充", "此处省略", "占位", "（略）", "(略)", "placeholder", "lorem ipsum")
NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")


def fail(errors, warnings=None, extra=None):
    payload = {"status": "rejected", "errors": errors, "warnings": warnings or []}
    if extra:
        payload.update(extra)
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    sys.exit(1)


def ok(payload):
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    sys.exit(0)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def find_list(case, key):
    """Locate a list field at top level or one nesting level down."""
    if isinstance(case.get(key), list):
        return case[key], "$." + key
    for name, value in sorted(case.items()):
        if isinstance(value, dict) and isinstance(value.get(key), list):
            return value[key], "$.%s.%s" % (name, key)
    return None, None


def numbers(text):
    return set(NUMBER_RE.findall(text or ""))


def cmd_index(args):
    case = load(args.case)
    case_id = case.get("case_id")
    if not isinstance(case_id, str) or not case_id:
        fail(["case.json missing non-empty case_id"])
    materials, mat_path = find_list(case, "materials")
    references, ref_path = find_list(case, "references")
    sections, sec_path = find_list(case, "required_sections")
    materials = materials or []
    references = references or []
    sections = sections or []
    errors = []
    seen = set()
    for item in materials:
        if not isinstance(item, dict) or not item.get("id") or not isinstance(item.get("text"), str):
            errors.append("material entries need id and text: %r" % (item,))
        elif item["id"] in seen:
            errors.append("duplicate material id: %s" % item["id"])
        else:
            seen.add(item["id"])
    ref_ids = set()
    for item in references:
        if not isinstance(item, dict) or not item.get("id"):
            errors.append("reference entries need id: %r" % (item,))
        elif item["id"] in ref_ids:
            errors.append("duplicate reference id: %s" % item["id"])
        else:
            ref_ids.add(item["id"])
    sec_ids = set()
    for item in sections:
        if not isinstance(item, dict) or not item.get("id") or not item.get("title"):
            errors.append("required_sections entries need id and title: %r" % (item,))
        elif item["id"] in sec_ids:
            errors.append("duplicate section id: %s" % item["id"])
        else:
            sec_ids.add(item["id"])
    if errors:
        fail(errors)
    locked = case.get("locked_texts", [])
    if not isinstance(locked, list) or any(not isinstance(x, str) for x in locked):
        fail(["locked_texts must be a list of strings"])
    inventory = {
        "case_id": case_id,
        "materials": [{"id": m["id"], "text": m["text"], "source_path": "%s[%d]" % (mat_path, i)}
                      for i, m in enumerate(materials)],
        "references": references,
        "required_sections": sections,
        "locked_texts": locked,
        "material_source_path": mat_path,
        "material_selection_verified": False,
        "output_contract": case.get("output_contract"),
    }
    template = {
        "case_id": case_id,
        "status": "partial",
        "sections": [{"id": s["id"], "title": s["title"], "text": "", "claims": []} for s in sections],
        "open_issues": ["全部章节尚待撰写"],
        "uncertainties": [],
    }
    dump(Path(args.out) / "inventory.json", inventory)
    dump(Path(args.out) / "manuscript.template.json", template)
    ok({"status": "indexed", "case_id": case_id, "material_count": len(materials),
        "reference_count": len(references), "section_count": len(sections),
        "material_source_path": mat_path,
        "note": "inventory is a draft extraction; verify ids/paths against the real input, then set material_selection_verified=true"})


def validate_schema(value, schema, path, errors):
    """Compact recursive JSON-schema subset: type/required/properties/items/enum/minLength/minItems/additionalProperties."""
    if not isinstance(schema, dict):
        return
    expected = schema.get("type")
    type_map = {"object": dict, "array": list, "string": str, "number": (int, float),
                "integer": int, "boolean": bool}
    if expected in type_map:
        py = type_map[expected]
        if expected in ("number", "integer") and isinstance(value, bool):
            errors.append("%s: expected type %s" % (path, expected))
            return
        if not isinstance(value, py):
            errors.append("%s: expected type %s" % (path, expected))
            return
    if "enum" in schema and value not in schema["enum"]:
        errors.append("%s: value not in enum %r" % (path, schema["enum"]))
    if isinstance(value, str) and len(value) < schema.get("minLength", 0):
        errors.append("%s: shorter than minLength %d" % (path, schema["minLength"]))
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append("%s: fewer than minItems %d" % (path, schema["minItems"]))
        item_schema = schema.get("items")
        if item_schema:
            for i, item in enumerate(value):
                validate_schema(item, item_schema, "%s[%d]" % (path, i), errors)
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append("%s: missing required field %s" % (path, key))
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errors.append("%s: additional property %s not allowed" % (path, key))
        for key, sub in props.items():
            if key in value:
                validate_schema(value[key], sub, "%s.%s" % (path, key), errors)


def source_text(source_id, materials, references):
    if source_id in materials:
        return materials[source_id]
    if source_id in references:
        ref = references[source_id]
        return " ".join(str(ref.get(k, "")) for k in ("title", "text", "abstract", "journal", "authors", "year"))
    return None


def validate_manuscript(inventory, manuscript):
    errors, warnings = [], []
    if not inventory.get("material_selection_verified"):
        errors.append("inventory not verified: confirm material ids/paths against the input first")
    if manuscript.get("case_id") != inventory.get("case_id"):
        errors.append("case_id mismatch between manuscript and inventory")
    materials = {m["id"]: m["text"] for m in inventory.get("materials", [])}
    references = {r["id"]: r for r in inventory.get("references", [])}
    required = {s["id"]: s for s in inventory.get("required_sections", [])}
    sections = manuscript.get("sections")
    if not isinstance(sections, list):
        errors.append("manuscript.sections must be a list")
        return errors, warnings
    seen = set()
    full_text_parts = []
    claim_ids = set()
    for sec in sections:
        sid = sec.get("id")
        if sid in seen:
            errors.append("duplicate section id: %s" % sid)
            continue
        seen.add(sid)
        if sid not in required:
            errors.append("section id not in required_sections: %s" % sid)
            continue
        text = sec.get("text", "")
        full_text_parts.append(text)
        if not isinstance(text, str) or not text.strip():
            errors.append("section %s has empty text" % sid)
        else:
            low = text.lower()
            for marker in PLACEHOLDER_MARKERS:
                if marker.lower() in low:
                    errors.append("section %s contains placeholder marker %s" % (sid, marker))
            min_chars = required[sid].get("min_chars")
            if isinstance(min_chars, int) and len(text) < min_chars:
                errors.append("section %s shorter than min_chars %d" % (sid, min_chars))
        claims = sec.get("claims", [])
        if not isinstance(claims, list):
            errors.append("section %s claims must be a list" % sid)
            continue
        for claim in claims:
            cid = claim.get("id")
            if not cid or cid in claim_ids:
                errors.append("claim id missing or duplicated: %r" % cid)
                continue
            claim_ids.add(cid)
            ctext = claim.get("text", "")
            if not isinstance(ctext, str) or not ctext.strip():
                errors.append("claim %s has empty text" % cid)
                continue
            if ctext not in text:
                errors.append("claim %s text does not appear verbatim in its section body" % cid)
            evidence = claim.get("evidence", [])
            if not isinstance(evidence, list) or not evidence:
                errors.append("claim %s has no evidence binding" % cid)
                continue
            cited_numbers = set()
            cited_sources = set()
            for ev in evidence:
                src = ev.get("source_id")
                quote = ev.get("quote", "")
                base = source_text(src, materials, references)
                if base is None:
                    errors.append("claim %s cites unknown source %s (fabricated source)" % (cid, src))
                    continue
                if not isinstance(quote, str) or not quote.strip():
                    errors.append("claim %s has empty evidence quote" % cid)
                    continue
                if quote not in base:
                    errors.append("claim %s evidence quote not verbatim in source %s" % (cid, src))
                    continue
                cited_sources.add(src)
                cited_numbers |= numbers(base)
            missing = numbers(ctext) - cited_numbers
            if missing:
                errors.append("claim %s contains numbers absent from cited sources: %s"
                              % (cid, ",".join(sorted(missing))))
            for ref_id in claim.get("citations", []):
                if ref_id not in references:
                    errors.append("claim %s cites unknown reference %s" % (cid, ref_id))
                elif ref_id not in cited_sources:
                    errors.append("claim %s citation %s lacks a verbatim evidence quote from that reference"
                                  % (cid, ref_id))
    for sid in required:
        if sid not in seen:
            errors.append("required section missing: %s" % sid)
    full_text = "\n".join(full_text_parts)
    for locked in inventory.get("locked_texts", []):
        if locked not in full_text:
            errors.append("locked text altered or missing: %.40s..." % locked)
    status = manuscript.get("status")
    if status not in ("complete", "partial", "failed"):
        errors.append("status must be complete/partial/failed")
    open_issues = manuscript.get("open_issues", [])
    if not isinstance(open_issues, list):
        errors.append("open_issues must be a list")
        open_issues = []
    if status == "complete":
        if open_issues:
            errors.append("partial or unfinished work cannot be marked complete: open_issues present")
        if not required and not sections:
            warnings.append("empty required_sections: nothing to write, confirm this matches the task")
    if status == "partial" and not open_issues:
        errors.append("partial status must list concrete open_issues")
    return errors, warnings


def cmd_check(args):
    inventory = load(args.inventory)
    manuscript = load(args.manuscript)
    errors, warnings = validate_manuscript(inventory, manuscript)
    if args.result:
        result = load(args.result)
        if result.get("case_id") != inventory.get("case_id"):
            errors.append("result.json case_id mismatch")
        if result.get("status") != manuscript.get("status"):
            errors.append("result.json status differs from manuscript status")
        contract = inventory.get("output_contract")
        if isinstance(contract, dict):
            validate_schema(result, contract, "$", errors)
        else:
            warnings.append("no machine-readable output_contract recorded; verify result fields manually")
    if errors:
        fail(errors, warnings)
    ok({"status": "checked", "errors": [], "warnings": warnings,
        "section_count": len(manuscript.get("sections", [])),
        "claim_count": sum(len(s.get("claims", [])) for s in manuscript.get("sections", []))})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p_index = sub.add_parser("index")
    p_index.add_argument("--case", required=True)
    p_index.add_argument("--out", required=True)
    p_check = sub.add_parser("check")
    p_check.add_argument("--inventory", required=True)
    p_check.add_argument("--manuscript", required=True)
    p_check.add_argument("--result")
    args = parser.parse_args()
    if args.command == "index":
        cmd_index(args)
    else:
        cmd_check(args)


if __name__ == "__main__":
    main()
