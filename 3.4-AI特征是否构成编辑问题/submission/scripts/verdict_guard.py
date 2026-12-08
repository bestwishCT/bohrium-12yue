#!/usr/bin/env python3
"""Context-verdict guard: binary revise/keep judgments for script-flagged candidates.

Subcommands:
  template --input candidates.json --out verdicts.template.json
  check    --input candidates.json --verdicts verdicts.json

The script validates coverage, strict binary verdicts, traceable verbatim evidence,
boundary protection and the no-rewrite rule. It deliberately does NOT decide verdicts
from pattern hits: semantic judgment belongs to the agent reading the context.

Python 3.9+ standard library only; deterministic.
"""
import argparse
import json
import sys
from pathlib import Path

DELETE_WORDS = ("删除", "删去", "去掉", "移除", "删掉", "削弱", "弱化", "remove", "delete", "weaken", "strip")
REWRITE_FIELDS = ("replacement", "replacement_text", "revised_text", "rewrite", "rewritten_text")


def proposes_deletion(text):
    """True if text proposes deletion/weakening; negated mentions (不删除/do not remove) are safe."""
    low = text.lower()
    for word in DELETE_WORDS:
        start = 0
        while True:
            idx = low.find(word, start)
            if idx < 0:
                break
            before = low[max(0, idx - 12):idx]
            negated = any(mark in before for mark in ("不", "勿", "禁", "避", "非", "未", "not ", "never", "no "))
            if not negated:
                return True
            start = idx + len(word)
    return False


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    sys.exit(code)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def context_texts(candidate):
    ctx = candidate.get("context", [])
    if isinstance(ctx, str):
        return [ctx]
    if isinstance(ctx, list):
        return [c for c in ctx if isinstance(c, str)]
    return []


def validate_input(data):
    errors = []
    if not isinstance(data.get("case_id"), str) or not data["case_id"]:
        errors.append("input missing case_id")
    candidates = data.get("candidates")
    if not isinstance(candidates, list):
        errors.append("input.candidates must be a list")
        return errors
    seen = set()
    for cand in candidates:
        cid = cand.get("id")
        if not cid or cid in seen:
            errors.append("candidate id missing or duplicated: %r" % cid)
        seen.add(cid)
        if not isinstance(cand.get("text"), str) or not cand["text"].strip():
            errors.append("candidate %s missing text" % cid)
        if not str(cand.get("location", "")).strip():
            errors.append("candidate %s missing location anchor" % cid)
    return errors


def cmd_template(args):
    data = load(args.input)
    errors = validate_input(data)
    if errors:
        emit({"status": "rejected", "errors": errors}, 1)
    template = {"case_id": data["case_id"], "judgments": []}
    for cand in data.get("candidates", []):
        template["judgments"].append({
            "id": cand["id"],
            "observed_feature": "",
            "verdict": "",
            "context_function": "",
            "evidence": [{"location": cand.get("location", ""), "quote": ""}],
            "handling_direction": "",
            "preserved_information": [],
        })
    dump(args.out, template)
    emit({"status": "templated", "candidate_count": len(template["judgments"]),
          "note": "skeleton only; read each candidate's context before choosing revise/keep"})


def validate_verdicts(data, verdicts):
    errors, warnings = [], []
    if verdicts.get("case_id") != data.get("case_id"):
        errors.append("case_id mismatch")
    candidates = {c["id"]: c for c in data.get("candidates", [])}
    judgments = verdicts.get("judgments")
    if not isinstance(judgments, list):
        errors.append("verdicts.judgments must be a list")
        return errors, warnings
    seen = set()
    for entry in judgments:
        cid = entry.get("id")
        if cid not in candidates:
            errors.append("judgment id outside candidate list (scope violation): %r" % cid)
            continue
        if cid in seen:
            errors.append("duplicate judgment for %s" % cid)
            continue
        seen.add(cid)
        cand = candidates[cid]
        for field in REWRITE_FIELDS:
            if field in entry:
                errors.append("%s contains rewrite field %s: this task delivers judgments, not rewritten text" % (cid, field))
        verdict = entry.get("verdict")
        if verdict in ("应修改", "应保留"):
            verdict = "revise" if verdict == "应修改" else "keep"
            entry["verdict"] = verdict
        if verdict not in ("revise", "keep"):
            errors.append("%s verdict must be strictly revise or keep (应修改/应保留), got %r" % (cid, verdict))
        feature = str(entry.get("observed_feature", "")).strip()
        function = str(entry.get("context_function", "")).strip()
        handling = str(entry.get("handling_direction", "")).strip()
        if not feature:
            errors.append("%s observed_feature empty" % cid)
        if not function:
            errors.append("%s context_function empty" % cid)
        elif feature and function == feature:
            errors.append("%s context_function repeats the formal feature; describe the role in this context" % cid)
        if not handling:
            errors.append("%s handling_direction empty" % cid)
        evidence = entry.get("evidence", [])
        if not isinstance(evidence, list) or not evidence:
            errors.append("%s has no traceable evidence" % cid)
        else:
            haystack = [cand.get("text", "")] + context_texts(cand)
            for ev in evidence:
                quote = ev.get("quote", "")
                if not str(ev.get("location", "")).strip():
                    errors.append("%s evidence missing location" % cid)
                if not isinstance(quote, str) or not quote.strip():
                    errors.append("%s evidence quote empty" % cid)
                elif not any(quote in text for text in haystack):
                    errors.append("%s evidence quote not verbatim in candidate text or its context (fabricated): %.30s..." % (cid, quote))
        if verdict == "keep" and proposes_deletion(handling):
            errors.append("%s keep verdict but handling proposes deletion/weakening: severe false-positive risk" % cid)
        if verdict == "revise":
            preserved = entry.get("preserved_information", [])
            if not isinstance(preserved, list) or not preserved or not all(isinstance(x, str) and x.strip() for x in preserved):
                errors.append("%s revise verdict must list non-empty preserved_information (what must not be lost)" % cid)
    for cid in candidates:
        if cid not in seen:
            errors.append("candidate missing from judgments: %s" % cid)
    return errors, warnings


def cmd_check(args):
    data = load(args.input)
    errors = validate_input(data)
    if errors:
        emit({"status": "rejected", "errors": errors}, 1)
    verdicts = load(args.verdicts)
    errors, warnings = validate_verdicts(data, verdicts)
    if errors:
        emit({"status": "rejected", "errors": errors, "warnings": warnings}, 1)
    counts = {"revise": 0, "keep": 0}
    for entry in verdicts["judgments"]:
        counts[entry["verdict"]] += 1
    emit({"status": "checked", "errors": [], "warnings": warnings,
          "candidate_count": len(data.get("candidates", [])), "verdict_counts": counts})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("template"); p.add_argument("--input", required=True); p.add_argument("--out", required=True)
    p = sub.add_parser("check"); p.add_argument("--input", required=True); p.add_argument("--verdicts", required=True)
    args = parser.parse_args()
    {"template": cmd_template, "check": cmd_check}[args.command](args)


if __name__ == "__main__":
    main()
