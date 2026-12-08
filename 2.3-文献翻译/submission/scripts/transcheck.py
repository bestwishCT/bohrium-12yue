#!/usr/bin/env python3
"""Glossary-locked bilingual translation gate for research papers.

Subcommands:
  segment: split source paragraphs, inventory protected tokens, emit translation template.
  check:   full paragraph coverage/order, glossary enforcement, number/citation/reference
           preservation, untranslated honesty, result contract.
Standard library only; deterministic; no network.
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?%?")
CITATION_RE = re.compile(r"\[\d+(?:\s*[,;–-]\s*\d+)*\]")
REF_RE = re.compile(r"\b(Eqs?|Equations?|Figs?|Figures?|Tables?|Schemes?)\.?\s*(\d+[a-z]?)\b|(图|表|式|方程)\s*(\d+[a-z]?)", re.I)
REF_KINDS = {"eq": "eq", "eqs": "eq", "equation": "eq", "equations": "eq", "fig": "fig", "figs": "fig", "figure": "fig", "figures": "fig", "table": "table", "tables": "table", "scheme": "scheme", "schemes": "scheme", "图": "fig", "表": "table", "式": "eq", "方程": "eq"}
CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")
STATUSES = {"translated", "untranslated"}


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
    return re.sub(r"\s+", " ", value).strip() if isinstance(value, str) else ""


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    raise SystemExit(code)


def protected_tokens(text):
    citations = CITATION_RE.findall(text)
    stripped = CITATION_RE.sub(" ", text)
    refs = []
    for match in REF_RE.finditer(stripped):
        word, number, cjk, cjk_number = match.groups()
        if word:
            refs.append(f"{REF_KINDS[word.casefold()]}:{number.casefold()}")
        else:
            refs.append(f"{REF_KINDS[cjk]}:{cjk_number.casefold()}")
    numbers = NUMBER_RE.findall(stripped)
    return {"numbers": numbers, "citations": citations, "references": refs}


def validate_source(doc):
    errors = []
    if not isinstance(doc, dict):
        return ["source must be an object"], []
    paragraphs = doc.get("paragraphs")
    if not isinstance(paragraphs, list):
        return ["source.paragraphs must be an array"], []
    seen = set()
    for index, paragraph in enumerate(paragraphs):
        label = f"paragraphs[{index}]"
        if not isinstance(paragraph, dict) or not clean_text(paragraph.get("para_id")):
            errors.append(f"{label}: para_id required")
            continue
        if paragraph["para_id"] in seen:
            errors.append(f"{label}: duplicate para_id {paragraph['para_id']}")
        seen.add(paragraph["para_id"])
        if not clean_text(paragraph.get("text")):
            errors.append(f"{label}: text must be non-empty")
    return errors, paragraphs


def command_segment(args):
    doc = read_json(args.source)
    errors, paragraphs = validate_source(doc)
    if errors:
        emit({"status": "invalid", "errors": errors[:40]}, 1)
    segments = []
    template = []
    for paragraph in paragraphs:
        tokens = protected_tokens(paragraph["text"])
        segments.append({"para_id": paragraph["para_id"], "page": paragraph.get("page"), "locator": paragraph.get("locator"), "text": paragraph["text"], "protected_tokens": tokens})
        template.append({"para_id": paragraph["para_id"], "source_text": paragraph["text"], "target_text": "", "status": "translated", "number_exemptions": [], "notes": ""})
    write_json(args.out + "/segments.json", {"case_id": clean_text(doc.get("case_id")), "source_language": clean_text(doc.get("source_language")), "target_language": clean_text(doc.get("target_language")), "output_contract": doc.get("output_contract"), "segments": segments})
    write_json(args.out + "/translation.template.json", template)
    emit({"status": "segmented", "paragraph_count": len(segments), "protected_token_count": sum(len(item["protected_tokens"]["numbers"]) + len(item["protected_tokens"]["citations"]) + len(item["protected_tokens"]["references"]) for item in segments), "segments": args.out + "/segments.json", "template": args.out + "/translation.template.json"})


def term_occurrences(term, text):
    if CJK_RE.search(term):
        return text.count(term)
    pattern = r"(?<!\w)" + re.escape(term) + r"(?!\w)"
    return len(re.findall(pattern, text, re.I))


def scalar_strings(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for child in value.values() for text in scalar_strings(child)]
    if isinstance(value, list):
        return [text for child in value for text in scalar_strings(child)]
    return []


def command_check(args):
    source = read_json(args.source)
    glossary = read_json(args.glossary)
    translation = read_json(args.translation)
    result = read_json(args.result)
    errors = []
    warnings = []
    src_errors, paragraphs = validate_source(source)
    errors.extend(f"source: {message}" for message in src_errors)
    by_id = {paragraph["para_id"]: paragraph for paragraph in paragraphs if isinstance(paragraph, dict) and clean_text(paragraph.get("para_id"))}
    if not isinstance(glossary, list):
        errors.append("glossary must be an array")
        glossary = []
    terms = {}
    for index, entry in enumerate(glossary):
        label = f"glossary[{index}]"
        if not isinstance(entry, dict) or not clean_text(entry.get("source_term")) or not clean_text(entry.get("target_term")):
            errors.append(f"{label}: source_term and target_term required")
            continue
        term = entry["source_term"]
        if term in terms:
            errors.append(f"{label}: duplicate source_term {term!r}")
            continue
        if not any(term_occurrences(term, paragraph["text"]) for paragraph in by_id.values()):
            errors.append(f"{label}: source_term {term!r} does not occur verbatim in any source paragraph (fabricated term)")
            continue
        variants = entry.get("rejected_variants", [])
        if not isinstance(variants, list) or not all(isinstance(item, str) for item in variants):
            errors.append(f"{label}: rejected_variants must be a list of strings")
            variants = []
        terms[term] = {"target_term": entry["target_term"], "rejected_variants": variants}
    if not isinstance(translation, list):
        errors.append("translation must be an array")
        translation = []
    seen = []
    untranslated = []
    for index, item in enumerate(translation):
        label = f"translation[{index}]"
        if not isinstance(item, dict) or item.get("para_id") not in by_id:
            errors.append(f"{label}: unknown or missing para_id")
            continue
        para_id = item["para_id"]
        if para_id in seen:
            errors.append(f"{label}: duplicate paragraph {para_id}")
            continue
        seen.append(para_id)
        status = item.get("status")
        if status not in STATUSES:
            errors.append(f"{para_id}: status must be translated/untranslated")
            continue
        if status == "untranslated":
            if not clean_text(item.get("notes")):
                errors.append(f"{para_id}: untranslated paragraph requires reason in notes")
            untranslated.append(para_id)
            continue
        target = item.get("target_text")
        if not clean_text(target):
            errors.append(f"{para_id}: empty target_text")
            continue
        source_text = by_id[para_id]["text"]
        if clean_text(target) == clean_text(source_text) and clean_text(source.get("source_language")) != clean_text(source.get("target_language")):
            errors.append(f"{para_id}: target identical to source; not a translation")
        for term, locked in terms.items():
            if term_occurrences(term, source_text):
                if locked["target_term"] not in target:
                    errors.append(f"{para_id}: glossary term {term!r} must use locked translation {locked['target_term']!r}")
                for variant in locked["rejected_variants"]:
                    if variant and variant in target:
                        errors.append(f"{para_id}: rejected variant {variant!r} of term {term!r} appears in target")
        source_tokens = protected_tokens(source_text)
        target_tokens = protected_tokens(target)
        exemptions = item.get("number_exemptions", [])
        if not isinstance(exemptions, list):
            errors.append(f"{para_id}: number_exemptions must be an array")
            exemptions = []
        allowed = Counter()
        for exemption in exemptions:
            if not isinstance(exemption, dict) or not clean_text(exemption.get("source_token")) or not clean_text(exemption.get("reason")):
                errors.append(f"{para_id}: exemption needs source_token and reason")
                continue
            if exemption["source_token"] not in source_tokens["numbers"]:
                errors.append(f"{para_id}: exemption token {exemption['source_token']!r} not present in source paragraph")
                continue
            allowed[exemption["source_token"]] += 1
        required_numbers = Counter(source_tokens["numbers"])
        required_numbers.subtract(allowed)
        missing_numbers = required_numbers - Counter(target_tokens["numbers"])
        if missing_numbers:
            errors.append(f"{para_id}: numbers lost in translation: {sorted(missing_numbers.elements())}")
        for key in ("citations", "references"):
            missing = Counter(source_tokens[key]) - Counter(target_tokens[key])
            if missing:
                errors.append(f"{para_id}: {key} lost in translation: {sorted(missing.elements())}")
    missing_paragraphs = [paragraph["para_id"] for paragraph in paragraphs if isinstance(paragraph, dict) and paragraph.get("para_id") not in seen]
    if missing_paragraphs:
        errors.append("missing paragraphs (full coverage required): " + ", ".join(missing_paragraphs[:20]))
    if seen != [paragraph["para_id"] for paragraph in paragraphs if isinstance(paragraph, dict) and paragraph.get("para_id") in seen]:
        errors.append("translation paragraph order differs from source order")
    if not isinstance(result, dict):
        errors.append("result must be an object")
        result = {}
    case_id = clean_text(source.get("case_id"))
    if case_id and result.get("case_id") != case_id:
        errors.append("result case_id does not match input")
    status = clean_text(result.get("status"))
    if status not in {"complete", "partial", "insufficient_evidence", "failed"}:
        errors.append("result.status must be complete/partial/insufficient_evidence/failed")
    if untranslated and status == "complete":
        errors.append("untranslated paragraphs exist; result cannot be complete")
    contract = source.get("output_contract")
    if isinstance(contract, dict):
        for key in contract.get("required", []):
            if key not in result:
                errors.append(f"result missing output_contract field: {key}")
    result_strings = scalar_strings(result)
    for para_id in by_id:
        if not any(para_id in text for text in result_strings):
            errors.append(f"result has no traceable reference to paragraph {para_id}")
    if not any(key in result for key in ("uncertainty", "limitations", "uncertainties")):
        warnings.append("no uncertainty/limitations field; confirm output_contract")
    emit({"status": "invalid" if errors else ("checked_with_warnings" if warnings else "checked"), "paragraph_count": len(by_id), "translated_count": len(seen) - len(untranslated), "untranslated": untranslated, "errors": errors[:60], "warnings": warnings}, 1 if errors else 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    segment = sub.add_parser("segment")
    segment.add_argument("--source", required=True)
    segment.add_argument("--out", required=True)
    segment.set_defaults(func=command_segment)
    check = sub.add_parser("check")
    check.add_argument("--source", required=True)
    check.add_argument("--glossary", required=True)
    check.add_argument("--translation", required=True)
    check.add_argument("--result", required=True)
    check.set_defaults(func=command_check)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError) as error:
        emit({"status": "error", "message": str(error)}, 2)


if __name__ == "__main__":
    main()
