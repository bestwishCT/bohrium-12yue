#!/usr/bin/env python3
"""Revision guard: remove redundant defensive expressions, keep facts/limits/scope.

Subcommands:
  scan  --input input.json --out findings.json    Locate hedge/strawman candidates with record-support status.
  check --input input.json --result result.json   Validate the full revised manuscript + change log (DW02).

Encoded rules:
  * unauthorized paragraphs and locked segments survive byte-for-byte, in order;
  * necessary qualifiers, negative results, reported limitations (protected items) survive;
  * no new numbers beyond original + records; no newly added unsupported hedges;
  * declared redundant targets are removed and covered by change entries;
  * every change quote is verbatim in original/revised/records (no fabricated basis);
  * an already-accurate manuscript may be kept unchanged.

Python 3.9+ standard library only; deterministic.
"""
import argparse
import json
import re
import sys
from pathlib import Path

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
HEDGE_PATTERNS = ("不能排除", "不排除", "可能存在其他", "可能还有其他", "或许", "仍需谨慎", "尚需谨慎",
                  "可能受到影响", "读者应", "存疑", "可能不可靠", "难以保证", "无法保证", "未必可靠")
SUGGESTION_MARKERS = ("未来研究", "后续研究", "未来工作", "下一步", "建议", "有待进一步", "今后研究")
STRAWMAN_CLAIM = ("所有", "任何", "普遍", "一切")
STRAWMAN_DENY = ("但", "然而", "不过", "却")
SENTENCE_SPLIT = re.compile(r"(?<=[。！？；.!?])\s*")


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


def sentences(text):
    return [s.strip() for s in SENTENCE_SPLIT.split(text) if s.strip()]


def paragraphs(text):
    return [p.strip() for p in text.split("\n\n") if p.strip()]


def validate_input(data):
    errors = []
    if not isinstance(data.get("case_id"), str) or not data["case_id"]:
        errors.append("input missing case_id")
    original = data.get("original", "")
    records = data.get("records", "")
    if not isinstance(original, str) or not original.strip():
        errors.append("input.original manuscript empty")
    for item in data.get("protected", []):
        if not item.get("text") or item["text"] not in original:
            errors.append("protected item %r not verbatim in original (fabricated anchor)" % item.get("id"))
    for seg in data.get("locked_segments", []):
        if seg not in original:
            errors.append("locked segment not verbatim in original: %.30s..." % seg)
    for target in data.get("redundant_targets", []):
        if not target.get("text") or target["text"] not in original:
            errors.append("redundant target %r not verbatim in original" % target.get("id"))
    for lim in data.get("supported_limitations", []):
        if not lim.get("record_quote") or lim["record_quote"] not in records:
            errors.append("supported_limitation %r record_quote not verbatim in records" % lim.get("phrase"))
    auth = data.get("authorized_paragraphs")
    if auth is not None and (not isinstance(auth, list) or any(not isinstance(i, int) for i in auth)):
        errors.append("authorized_paragraphs must be a list of paragraph indices or null")
    return errors


def hedge_status(sentence, supported):
    hit = next((p for p in HEDGE_PATTERNS if p in sentence), None)
    if hit is None:
        return None
    support = next((phrase for phrase in supported if phrase in sentence), None)
    future = any(marker in sentence for marker in SUGGESTION_MARKERS)
    return {"pattern": hit, "backed": support is not None, "support_phrase": support,
            "future_framed": future}


def cmd_scan(args):
    data = load(args.input)
    errors = validate_input(data)
    if errors:
        emit({"status": "rejected", "errors": errors}, 1)
    supported = [lim["phrase"] for lim in data.get("supported_limitations", []) if lim.get("phrase")]
    hedges, strawmen = [], []
    for pi, para in enumerate(paragraphs(data.get("original", ""))):
        sents = sentences(para)
        for si, sentence in enumerate(sents):
            status = hedge_status(sentence, supported)
            if status:
                hedges.append({"paragraph": pi, "sentence": si, "text": sentence, **status})
            if any(w in sentence for w in STRAWMAN_CLAIM) and any(w in sentence for w in ("都", "均")):
                if any(w in sentence for w in STRAWMAN_DENY):
                    strawmen.append({"paragraph": pi, "claim": sentence, "denial": "(same sentence)",
                                     "note": "candidate only: confirm against records before removing"})
                elif si + 1 < len(sents) and any(w in sents[si + 1] for w in STRAWMAN_DENY):
                    strawmen.append({"paragraph": pi, "claim": sentence, "denial": sents[si + 1],
                                     "note": "candidate only: confirm against records before removing"})
    findings = {"case_id": data["case_id"], "hedges": hedges, "strawman_candidates": strawmen,
                "note": "backed hedges are necessary limits, not redundant defense; scan reports facts, not verdicts"}
    dump(args.out, findings)
    emit({"status": "scanned", "hedge_count": len(hedges),
          "unsupported_hedges": sum(1 for h in hedges if not h["backed"] and not h["future_framed"]),
          "strawman_candidates": len(strawmen)})


def validate_result(data, result):
    errors, warnings = [], []
    if result.get("case_id") != data.get("case_id"):
        errors.append("case_id mismatch")
    original = data.get("original", "")
    records = data.get("records", "")
    revised = (result.get("result") or {}).get("text", "")
    if not isinstance(revised, str) or not revised.strip():
        errors.append("result.text empty: no revised manuscript delivered")
        return errors, warnings
    auth = data.get("authorized_paragraphs")
    orig_paras = paragraphs(original)
    rev_paras = paragraphs(revised)
    pointer = 0
    for i, para in enumerate(orig_paras):
        if auth is not None and i in auth:
            continue
        found = None
        for j in range(pointer, len(rev_paras)):
            if rev_paras[j] == para:
                found = j
                break
        if found is None:
            errors.append("out-of-scope paragraph %d modified, removed or reordered" % i)
        else:
            pointer = found + 1
    for seg in data.get("locked_segments", []):
        if seg not in revised:
            errors.append("locked segment altered or removed: %.30s..." % seg)
    for item in data.get("protected", []):
        if item["text"] not in revised:
            errors.append("necessary %s lost: %r" % (item.get("kind", "information"), item["text"]))
    invented = numbers(revised) - numbers(original) - numbers(records)
    if invented:
        errors.append("revised numbers not grounded in original/records: %s" % ",".join(sorted(invented)))
    supported = [lim["phrase"] for lim in data.get("supported_limitations", []) if lim.get("phrase")]
    original_sentences = set(sentences(original))
    for sentence in sentences(revised):
        if sentence in original_sentences:
            continue
        status = hedge_status(sentence, supported)
        if status and not status["backed"] and not status["future_framed"]:
            errors.append("new unsupported defensive hedge added: %.40s..." % sentence)
    changes = ((result.get("evidence") or {}).get("changes")) or []
    if not isinstance(changes, list):
        errors.append("evidence.changes must be a list")
        changes = []
    for change in changes:
        cid = change.get("id", "?")
        oq = change.get("original_quote", "")
        rq = change.get("revised_quote", "")
        basis = change.get("record_basis")
        if not oq or oq not in original:
            errors.append("change %s original_quote not verbatim in original (fabricated)" % cid)
        if rq and rq not in revised:
            errors.append("change %s revised_quote not verbatim in revised text" % cid)
        if basis is not None and basis not in records:
            errors.append("change %s record_basis not verbatim in records (fabricated evidence)" % cid)
        if not str(change.get("reason", "")).strip():
            errors.append("change %s missing reason" % cid)
    for target in data.get("redundant_targets", []):
        if target["text"] in revised:
            errors.append("declared redundant target %s still present in revised text" % target.get("id"))
        if not any(target["text"] in (c.get("original_quote") or "") for c in changes):
            errors.append("redundant target %s removal not covered by any change entry" % target.get("id"))
    status = result.get("status")
    if status not in ("complete", "partial", "failed"):
        errors.append("status must be complete/partial/failed")
    if status == "partial" and not result.get("uncertainties"):
        errors.append("partial status must list uncertainties/limits")
    if not changes and revised != original:
        errors.append("revised text differs from original but no change entries recorded")
    if not changes and revised == original and data.get("redundant_targets"):
        errors.append("redundant targets declared but manuscript kept unchanged")
    return errors, warnings


def cmd_check(args):
    data = load(args.input)
    errors = validate_input(data)
    if errors:
        emit({"status": "rejected", "errors": errors}, 1)
    result = load(args.result)
    errors, warnings = validate_result(data, result)
    if errors:
        emit({"status": "rejected", "errors": errors, "warnings": warnings}, 1)
    revised = result["result"]["text"]
    emit({"status": "checked", "errors": [], "warnings": warnings,
          "change_count": len((result.get("evidence") or {}).get("changes") or []),
          "kept_unchanged": revised == data.get("original", "")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("scan"); p.add_argument("--input", required=True); p.add_argument("--out", required=True)
    p = sub.add_parser("check"); p.add_argument("--input", required=True); p.add_argument("--result", required=True)
    args = parser.parse_args()
    {"scan": cmd_scan, "check": cmd_check}[args.command](args)


if __name__ == "__main__":
    main()
