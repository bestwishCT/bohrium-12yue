#!/usr/bin/env python3
"""Bilingual terminology library builder/auditor with evidence and maintenance guards.

Subcommands:
  check    --terms T --pending P --sources S --evidence E --cards DIR [--changes C --old OLD]
  assemble --input input.json --work DIR --out DIR

Encoded rules:
  * every collected term carries zh/en/subfield/definition/usage_boundary/evidence/status;
  * every evidence quote is verbatim in the actual source card, with locator and read scope;
  * keyword occurrence alone never establishes a definition: collected terms need at least
    one definition/usage evidence whose quote contains the zh or en expression;
  * duplicates must be merged with a recorded destination, never silently dropped;
  * pending entries need a reason and an honest status (missing/unread/access_failed/concept_mismatch);
  * maintenance keeps stable IDs: every old term survives, is pending, or is merged with a
    destination; modifications need before/after change records matching the old values.

Python 3.9+ standard library only; deterministic; offline.
"""
import argparse
import json
import re
import sys
from pathlib import Path

TERM_FIELDS = ("id", "zh", "en", "subfield", "definition", "usage_boundary", "evidence_ids", "status")
PENDING_STATUS = ("missing", "unread", "access_failed", "concept_mismatch")
EVIDENCE_KINDS = ("definition", "usage", "keyword_hit")
CHANGE_TYPES = ("merge", "revise", "add", "remove_to_pending")


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    sys.exit(code)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def norm(text):
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def validate(terms, pending, sources, evidence, cards_dir, changes=None, old=None):
    errors, warnings = [], []
    cards = {}
    src_by_id = {}
    for src in sources:
        sid = src.get("id")
        if not sid or sid in src_by_id:
            errors.append("source id missing or duplicated: %r" % sid)
            continue
        src_by_id[sid] = src
        access = src.get("access", "provided")
        if access not in ("provided", "missing", "unread", "access_failed"):
            errors.append("source %s access status invalid: %r" % (sid, access))
        if access == "provided":
            card = src.get("card")
            path = Path(cards_dir) / card if card else None
            if not card or path is None or not path.is_file():
                errors.append("source %s declares provided but card file missing: %r" % (sid, card))
            else:
                cards[sid] = path.read_text(encoding="utf-8")
    ev_by_id = {}
    for ev in evidence:
        eid = ev.get("id")
        if not eid or eid in ev_by_id:
            errors.append("evidence id missing or duplicated: %r" % eid)
            continue
        ev_by_id[eid] = ev
        sid = ev.get("source_id")
        if sid not in src_by_id:
            errors.append("evidence %s references unknown source %s" % (eid, sid))
            continue
        if ev.get("kind") not in EVIDENCE_KINDS:
            errors.append("evidence %s kind invalid: %r" % (eid, ev.get("kind")))
        if not str(ev.get("locator", "")).strip():
            errors.append("evidence %s missing locator" % eid)
        if not str(ev.get("read_scope", "")).strip():
            errors.append("evidence %s missing actual read_scope" % eid)
        quote = ev.get("quote", "")
        if not isinstance(quote, str) or not quote.strip():
            errors.append("evidence %s quote empty" % eid)
        elif sid in cards:
            if quote not in cards[sid]:
                errors.append("evidence %s quote not verbatim in source card %s (fabricated)" % (eid, sid))
        elif src_by_id[sid].get("access") == "provided":
            errors.append("evidence %s quotes an unreadable card" % eid)
    seen_pairs = {}
    term_ids = set()
    for term in terms:
        tid = term.get("id")
        if not tid or tid in term_ids:
            errors.append("term id missing or duplicated: %r" % tid)
            continue
        term_ids.add(tid)
        for field in TERM_FIELDS:
            if field not in term or term[field] in ("", None, []):
                if field == "evidence_ids":
                    errors.append("term %s missing evidence_ids" % tid)
                elif field not in ("aliases",):
                    errors.append("term %s missing field %s" % (tid, field))
        if term.get("status") != "collected":
            errors.append("term %s status must be collected (review status recorded separately)" % tid)
        pair = (norm(term.get("zh")), norm(term.get("en")))
        if pair in seen_pairs:
            errors.append("duplicate term pair %s/%s (%s and %s): merge with a recorded destination"
                          % (term.get("zh"), term.get("en"), seen_pairs[pair], tid))
        else:
            seen_pairs[pair] = tid
        evs = [ev_by_id.get(eid) for eid in term.get("evidence_ids", [])]
        for eid, ev in zip(term.get("evidence_ids", []), evs):
            if ev is None:
                errors.append("term %s references unknown evidence %s" % (tid, eid))
        solid = [ev for ev in evs if ev and ev.get("kind") in ("definition", "usage")
                 and (norm(term.get("zh")) in norm(ev.get("quote")) or norm(term.get("en")) in norm(ev.get("quote")))]
        if not solid:
            errors.append("term %s collected without definition/usage evidence containing its zh or en expression "
                          "(keyword occurrence alone is not a definition); move to pending" % tid)
    pend_ids = set()
    for item in pending:
        pid = item.get("id")
        if not pid or pid in pend_ids:
            errors.append("pending id missing or duplicated: %r" % pid)
        pend_ids.add(pid)
        if not str(item.get("reason", "")).strip():
            errors.append("pending %s missing reason" % pid)
        if item.get("status") not in PENDING_STATUS:
            errors.append("pending %s status must be one of %s" % (pid, "/".join(PENDING_STATUS)))
        if not item.get("zh") and not item.get("en"):
            errors.append("pending %s missing both expressions" % pid)
    if changes is not None:
        change_ids = set()
        old_by_id = {t.get("id"): t for t in (old or [])}
        merges = {}
        for change in changes:
            cid = change.get("id")
            if not cid or cid in change_ids:
                errors.append("change id missing or duplicated: %r" % cid)
            change_ids.add(cid)
            ctype = change.get("type")
            if ctype not in CHANGE_TYPES:
                errors.append("change %s type invalid: %r" % (cid, ctype))
            if not str(change.get("justification", "")).strip():
                errors.append("change %s missing justification" % cid)
            tid = change.get("term_id")
            if ctype == "merge":
                dest = change.get("merge_to")
                if not dest:
                    errors.append("change %s merge without merge_to destination" % cid)
                elif dest not in term_ids:
                    errors.append("change %s merge destination %s not in new terms" % (cid, dest))
                else:
                    merges[tid] = dest
            if ctype == "revise":
                before = change.get("before") or {}
                old_term = old_by_id.get(tid)
                if old_term is None:
                    errors.append("change %s revises unknown old term %s" % (cid, tid))
                else:
                    for field, value in before.items():
                        if old_term.get(field) != value:
                            errors.append("change %s before value for %s does not match old table (fabricated history)" % (cid, field))
                if not change.get("after"):
                    errors.append("change %s revise missing after values" % cid)
            for eid in change.get("evidence_ids", []):
                if eid not in ev_by_id:
                    errors.append("change %s references unknown evidence %s" % (cid, eid))
        if old is not None:
            new_by_id = {t.get("id"): t for t in terms}
            for oid, old_term in old_by_id.items():
                if oid in new_by_id:
                    diffs = [f for f in TERM_FIELDS if f in old_term and old_term.get(f) != new_by_id[oid].get(f)]
                    if diffs and not any(c.get("type") == "revise" and c.get("term_id") == oid for c in changes):
                        errors.append("old term %s modified without a revise change record (fields: %s)" % (oid, ",".join(diffs)))
                elif oid in pend_ids:
                    continue
                elif oid in merges:
                    continue
                else:
                    errors.append("old term %s silently deleted: keep, move to pending, or record a merge" % oid)
    return errors, warnings


def cmd_check(args):
    terms = load(args.terms)
    pending = load(args.pending)
    sources = load(args.sources)
    evidence = load(args.evidence)
    changes = load(args.changes) if args.changes else None
    old = load(args.old) if args.old else None
    errors, warnings = validate(terms, pending, sources, evidence, args.cards, changes, old)
    if errors:
        emit({"status": "rejected", "errors": errors, "warnings": warnings}, 1)
    emit({"status": "checked", "errors": [], "warnings": warnings,
          "term_count": len(terms), "pending_count": len(pending), "evidence_count": len(evidence)})


def cmd_assemble(args):
    case = load(args.input)
    work = Path(args.work)
    terms = load(work / "terms.json")
    pending = load(work / "pending.json")
    sources = load(work / "sources.json")
    evidence = load(work / "evidence.json")
    changes = load(work / "changes.json") if (work / "changes.json").is_file() else []
    old = load(work / "old-terms.json") if (work / "old-terms.json").is_file() else None
    cards_dir = work / "source-cards"
    errors, warnings = validate(terms, pending, sources, evidence, str(cards_dir), changes, old)
    if errors:
        emit({"status": "rejected", "errors": errors, "warnings": warnings}, 1)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    dump(out / "terms.json", terms)
    dump(out / "pending.json", pending)
    dump(out / "sources.json", sources)
    dump(out / "evidence.json", evidence)
    dump(out / "changes.json", changes)
    target = (case.get("brief") or {}).get("target_count")
    run_log = {
        "case_id": case.get("case_id"),
        "steps": ["read task", "collect candidates", "read evidence", "verify concepts",
                  "emit terms and pending", "check links", "save run and version changes"],
        "network_used": False,
        "tools": ["python3 stdlib", "local source cards"],
        "term_count": len(terms), "pending_count": len(pending),
        "target_count": target,
        "target_met": (target is None or len(terms) >= target),
        "unfinished": [] if (target is None or len(terms) >= target) else
                      ["collected %d of target %d; no terms fabricated to reach the target" % (len(terms), target)],
    }
    dump(out / "run-log.json", run_log)
    lines = ["# 建表运行摘要", "",
             "- 案例：%s" % case.get("case_id"),
             "- 领域：%s" % (case.get("brief") or {}).get("domain", ""),
             "- 收录术语：%d；待补证：%d；证据：%d；变更：%d" % (len(terms), len(pending), len(evidence), len(changes)),
             "- 目标数量：%s；实际达成：%s" % (target, run_log["target_met"]),
             "- 运行条件：离线，仅使用随包来源卡；未声称联网检索。", "", "## 待补证项", ""]
    for item in pending:
        lines.append("- %s（%s/%s）：%s [%s]" % (item.get("id"), item.get("zh", ""), item.get("en", ""),
                                               item.get("reason", ""), item.get("status")))
    if not pending:
        lines.append("（无）")
    lines += ["", "## 限制", "",
              "- 结构检查通过不等于学术核验通过；概念对应由整理者依据原文判断并留证据。",
              "- 来源卡为节选；实际阅读范围见 evidence.read_scope。"]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    emit({"status": "assembled", "term_count": len(terms), "pending_count": len(pending),
          "files": sorted(p.name for p in out.iterdir() if p.is_file()),
          "target_met": run_log["target_met"]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("check")
    p.add_argument("--terms", required=True); p.add_argument("--pending", required=True)
    p.add_argument("--sources", required=True); p.add_argument("--evidence", required=True)
    p.add_argument("--cards", required=True); p.add_argument("--changes"); p.add_argument("--old")
    p = sub.add_parser("assemble")
    p.add_argument("--input", required=True); p.add_argument("--work", required=True); p.add_argument("--out", required=True)
    args = parser.parse_args()
    {"check": cmd_check, "assemble": cmd_assemble}[args.command](args)


if __name__ == "__main__":
    main()
