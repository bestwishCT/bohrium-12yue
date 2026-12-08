#!/usr/bin/env python3
"""Fidelity guard for passage-level scientific rewriting (only numbered targets).

Subcommands:
  template --input targets.json --out rewrites.template.json
  check    --input targets.json --rewrites rewrites.json
  assemble --input targets.json --rewrites rewrites.json --out full.txt

Input schema (built by the agent from the case Word file; see references/input-schema.md):
  case_id, passages: [{id, original, keep_option?, lock_verbatim?,
                       protected: {qualifiers: [], citations: [], facts: []}}],
  document: [{index, text, passage_id?}]  (full paragraph list, unnumbered = out of scope),
  context: optional extra material text used only for number grounding.

Python 3.9+ standard library only; deterministic.
"""
import argparse
import json
import re
import sys
from pathlib import Path

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
CITE_RE = re.compile(r"\[\d+(?:[,，–-]\d+)*\]|\([A-Z][A-Za-z'-]+(?: et al\.)?,? \d{4}\)")


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    sys.exit(code)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def numbers(text):
    return set(NUMBER_RE.findall(text or ""))


def protected_items(passage):
    prot = passage.get("protected", {})
    items = []
    for kind in ("qualifiers", "citations", "facts"):
        for value in prot.get(kind, []):
            items.append({"kind": kind[:-1] if kind.endswith("s") else kind, "item": value})
    return items


def validate_input(data):
    errors = []
    if not isinstance(data.get("case_id"), str) or not data["case_id"]:
        errors.append("input missing case_id")
    passages = data.get("passages")
    if not isinstance(passages, list):
        errors.append("input.passages must be a list")
        return errors
    seen = set()
    for p in passages:
        pid = p.get("id")
        if not pid or pid in seen:
            errors.append("passage id missing or duplicated: %r" % pid)
        seen.add(pid)
        if not isinstance(p.get("original"), str) or not p["original"].strip():
            errors.append("passage %s missing original text" % pid)
        prot = p.get("protected", {})
        if not isinstance(prot, dict):
            errors.append("passage %s protected must be an object" % pid)
        else:
            for kind in ("qualifiers", "citations", "facts"):
                for value in prot.get(kind, []):
                    if not isinstance(value, str) or value not in p.get("original", ""):
                        errors.append("passage %s protected %s item not verbatim in original: %r" % (pid, kind, value))
    document = data.get("document", [])
    if not isinstance(document, list):
        errors.append("input.document must be a list")
    else:
        doc_ids = [para.get("passage_id") for para in document if para.get("passage_id")]
        if sorted(doc_ids) != sorted(seen):
            errors.append("document passage_id set does not match passages list")
        for para in document:
            if para.get("passage_id"):
                match = next((p for p in passages if p["id"] == para["passage_id"]), None)
                if match and para.get("text") != match["original"]:
                    errors.append("document text for %s differs from passage original" % para["passage_id"])
    return errors


def cmd_template(args):
    data = load(args.input)
    errors = validate_input(data)
    if errors:
        emit({"status": "rejected", "errors": errors}, 1)
    template = {"case_id": data["case_id"], "items": []}
    for p in data.get("passages", []):
        template["items"].append({
            "id": p["id"],
            "replacement": "",
            "kept_asis": False,
            "retained_reason": "",
            "checklist": [{"kind": it["kind"], "item": it["item"], "status": "preserved"}
                          for it in protected_items(p)],
            "change_notes": [],
        })
    dump(args.out, template)
    emit({"status": "templated", "passage_count": len(template["items"]),
          "note": "skeleton only, not an answer; fill replacements and verify each checklist item"})


def validate_rewrites(data, rewrites):
    errors, warnings = [], []
    if rewrites.get("case_id") != data.get("case_id"):
        errors.append("case_id mismatch")
    passages = {p["id"]: p for p in data.get("passages", [])}
    context_numbers = numbers(data.get("context", ""))
    items = rewrites.get("items")
    if not isinstance(items, list):
        errors.append("rewrites.items must be a list")
        return errors, warnings
    seen = set()
    for item in items:
        pid = item.get("id")
        if pid not in passages:
            errors.append("rewrite id outside numbered targets (scope violation): %r" % pid)
            continue
        if pid in seen:
            errors.append("duplicate rewrite for %s" % pid)
            continue
        seen.add(pid)
        passage = passages[pid]
        original = passage["original"]
        replacement = item.get("replacement", "")
        if not isinstance(replacement, str) or not replacement.strip():
            errors.append("%s replacement empty" % pid)
            continue
        kept = bool(item.get("kept_asis"))
        if kept:
            if replacement != original:
                errors.append("%s kept_asis but replacement differs from original" % pid)
            if not str(item.get("retained_reason", "")).strip():
                errors.append("%s kept_asis requires a retained_reason" % pid)
            if not (passage.get("keep_option") or passage.get("lock_verbatim")):
                warnings.append("%s kept as-is without a declared keep_option; improvement expected" % pid)
        if passage.get("lock_verbatim") and replacement != original:
            errors.append("%s is lock_verbatim and must be preserved byte-for-byte" % pid)
        for it in protected_items(passage):
            if it["item"] not in replacement:
                errors.append("%s necessary %s lost: %r" % (pid, it["kind"], it["item"]))
        dropped = numbers(original) - numbers(replacement)
        if dropped:
            errors.append("%s numbers dropped from original: %s" % (pid, ",".join(sorted(dropped))))
        invented = numbers(replacement) - numbers(original) - context_numbers
        if invented:
            errors.append("%s numbers not grounded in original or context: %s" % (pid, ",".join(sorted(invented))))
        orig_cites = set(CITE_RE.findall(original))
        new_cites = set(CITE_RE.findall(replacement))
        for cite in sorted(orig_cites - new_cites):
            errors.append("%s citation lost or moved out of its passage: %s" % (pid, cite))
        for cite in sorted(new_cites - orig_cites):
            errors.append("%s citation added/moved into this passage (attribution change): %s" % (pid, cite))
        checklist = item.get("checklist", [])
        if not isinstance(checklist, list):
            errors.append("%s checklist must be a list" % pid)
            continue
        declared = {(it["kind"], it["item"]) for it in protected_items(passage)}
        covered = set()
        for entry in checklist:
            key = (entry.get("kind"), entry.get("item"))
            if key not in declared:
                errors.append("%s checklist item not a declared protected item (fabricated): %r" % (pid, key))
                continue
            covered.add(key)
            if entry.get("status") != "preserved":
                errors.append("%s checklist status for %r must be preserved after verification" % (pid, key[1]))
        for key in sorted(declared - covered):
            errors.append("%s checklist missing protected item: %r" % (pid, key[1]))
    for pid in passages:
        if pid not in seen:
            errors.append("target passage missing from rewrites: %s" % pid)
    return errors, warnings


def cmd_check(args):
    data = load(args.input)
    errors = validate_input(data)
    if errors:
        emit({"status": "rejected", "errors": errors}, 1)
    rewrites = load(args.rewrites)
    errors, warnings = validate_rewrites(data, rewrites)
    if errors:
        emit({"status": "rejected", "errors": errors, "warnings": warnings}, 1)
    emit({"status": "checked", "errors": [], "warnings": warnings,
          "passage_count": len(data.get("passages", [])),
          "kept_asis": sorted(i["id"] for i in rewrites["items"] if i.get("kept_asis"))})


def cmd_assemble(args):
    data = load(args.input)
    errors = validate_input(data)
    if errors:
        emit({"status": "rejected", "errors": errors}, 1)
    rewrites = load(args.rewrites)
    errors, warnings = validate_rewrites(data, rewrites)
    if errors:
        emit({"status": "rejected", "errors": errors, "warnings": warnings}, 1)
    replacements = {i["id"]: i["replacement"] for i in rewrites["items"]}
    lines, replaced = [], []
    for para in sorted(data.get("document", []), key=lambda x: x["index"]):
        pid = para.get("passage_id")
        if pid:
            lines.append(replacements[pid])
            replaced.append(pid)
        else:
            lines.append(para["text"])
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n\n".join(lines) + "\n", encoding="utf-8")
    emit({"status": "assembled", "replaced": sorted(replaced),
          "untouched_paragraphs": sum(1 for p in data.get("document", []) if not p.get("passage_id")),
          "note": "unnumbered paragraphs copied byte-for-byte from input"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("template"); p.add_argument("--input", required=True); p.add_argument("--out", required=True)
    p = sub.add_parser("check"); p.add_argument("--input", required=True); p.add_argument("--rewrites", required=True)
    p = sub.add_parser("assemble"); p.add_argument("--input", required=True); p.add_argument("--rewrites", required=True); p.add_argument("--out", required=True)
    args = parser.parse_args()
    {"template": cmd_template, "check": cmd_check, "assemble": cmd_assemble}[args.command](args)


if __name__ == "__main__":
    main()
