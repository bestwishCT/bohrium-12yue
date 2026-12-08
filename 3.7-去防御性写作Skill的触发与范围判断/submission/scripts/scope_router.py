#!/usr/bin/env python3
"""Per-turn task/object/version/scope router and delivery guard.

Subcommands:
  route --turn turn.json --out decision.json    Deterministic decision support (cues, version, scope, ambiguity).
  check --turn turn.json --decision decision.json --delivery delivery.json
                                                Enforce the delivery contract for the resolved tasks.

Encoded rules:
  * faithful tasks (translate/quote/excerpt) must not lose content: full sentence alignment,
    number preservation and negation preservation; quotes verbatim;
  * editing tasks may only change authorized sentences; protected strings survive;
    numbers grounded in source + evidence;
  * ambiguous purpose with a fixed object -> clarification, not a guessed draft;
  * the source version used must be the one resolved for this turn;
  * verbatim blocks (e.g. coauthor comments) survive byte-for-byte.

Route output is support, not an oracle: the agent confirms against the actual request.
Python 3.9+ standard library only; deterministic.
"""
import argparse
import json
import re
import sys
from pathlib import Path

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
SENTENCE_SPLIT = re.compile(r"(?<=[。！？；.!?])\s*")
NEG_ZH = ("不", "没", "未", "无", "非", "否")
NEG_EN = ("no", "not", "never", "n't", "without", "neither", "nor", "fail")

ACTION_CUES = [
    ("faithful_translate", ("忠实", "保留原意", "核对原意", "完整忠实地译", "忠实地译")),
    ("verbatim_quote", ("原样", "摘录", "照录", "逐字引用")),
    ("dehedge_edit", ("清理", "去除", "去退让", "润色", "改顺", "清理无据退让")),
    ("submission_edit", ("供投稿", "投稿改稿", "使论证直接")),
    ("judge_only", ("只判断", "仅判断", "只作判断", "逐项判断")),
    ("draft", ("起草", "写一版讨论", "起草讨论")),
    ("explain", ("解释", "概念说明", "解释概念")),
]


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
    return [s.strip() for s in SENTENCE_SPLIT.split(text or "") if s.strip()]


def has_negation(text):
    low = (text or "").lower()
    return any(m in text for m in NEG_ZH) or any(re.search(r"\b%s\b" % re.escape(m) if m.isalpha() else re.escape(m), low) for m in NEG_EN)


def all_attachments(turn):
    pool = []
    for hist in turn.get("history", []):
        for att in hist.get("attachments", []):
            pool.append(att)
    pool.extend(turn.get("attachments", []))
    return pool


def find_source(turn, name, version):
    for att in reversed(all_attachments(turn)):
        if att.get("name") == name and (version is None or att.get("version") == version):
            return att
    return None


def resolve_version(turn, request):
    """Resolve (source_name, version) from explicit references; earliest for 最初, current for 这次/刚发来."""
    pool = all_attachments(turn)
    names = sorted({att.get("name") for att in pool if att.get("name")})
    mentioned = [n for n in names if n and n in request]
    if not mentioned:
        return None, None
    name = mentioned[0]
    versions = [att for att in pool if att.get("name") == name]
    if "最初" in request or "最早" in request:
        return name, versions[0].get("version")
    current = [att for att in turn.get("attachments", []) if att.get("name") == name]
    if current or "这次" in request or "刚发来" in request or "改用" in request:
        att = current[0] if current else versions[-1]
        return name, att.get("version")
    return name, versions[-1].get("version")


def detect_scope(request):
    if re.search(r"(只|仅).{0,8}首句", request):
        return {"type": "sentences", "indices": [0]}
    if re.search(r"(只|仅).{0,6}一段", request) or "只给一段" in request:
        return {"type": "paragraph_count", "count": 1}
    return {"type": "full"}


def cmd_route(args):
    turn = load(args.turn)
    request = turn.get("request", "")
    cues = []
    for action, words in ACTION_CUES:
        hits = [w for w in words if w in request]
        if hits:
            cues.append({"action": action, "matched": hits})
    name, version = resolve_version(turn, request)
    scope = detect_scope(request)
    history_purposes = sorted({p for hist in turn.get("history", []) for p in hist.get("purposes", [])})
    needs_clarification = False
    question = ""
    if not cues:
        object_fixed = bool(name) or ("原稿" in request) or ("继续处理" in request)
        if object_fixed and len(history_purposes) > 1:
            needs_clarification = True
            question = "对象已明确但本轮用途未指定；此前存在多种用途（%s）。请确认本轮是忠实核对还是投稿清稿，或其他动作。" % "、".join(history_purposes)
        else:
            needs_clarification = True
            question = "本轮动作无法从请求中唯一确定，请确认要执行的动作与范围。"
    decision = {
        "case_id": turn.get("case_id"),
        "request_id": turn.get("request_id"),
        "cues": cues,
        "resolved_source": {"name": name, "version": version},
        "scope": scope,
        "history_purposes": history_purposes,
        "needs_clarification": needs_clarification,
        "clarification_question": question,
        "tasks": [],
        "note": "support only: agent must confirm actions/objects/scope against the actual request before delivery",
    }
    dump(args.out, decision)
    emit({"status": "routed", "cue_actions": [c["action"] for c in cues],
          "resolved_source": decision["resolved_source"], "scope": scope,
          "needs_clarification": needs_clarification})


def check_faithful_translate(task, output, source_text, errors, label):
    text = output.get("text", "")
    alignment = output.get("alignment", [])
    if not isinstance(alignment, list) or not alignment:
        errors.append("%s faithful translation requires full sentence alignment" % label)
        return
    src_sents = sentences(source_text)
    covered = []
    for pair in alignment:
        ss = pair.get("source_sentence", "")
        ts = pair.get("translated_sentence", "")
        if ss not in source_text:
            errors.append("%s alignment source_sentence not verbatim in source: %.30s..." % (label, ss))
        if not str(ts).strip():
            errors.append("%s alignment has empty translation for: %.30s..." % (label, ss))
        covered.append(ss)
    for sent in src_sents:
        if sent not in covered:
            errors.append("%s source sentence dropped in translation (content loss): %.30s..." % (label, sent))
    missing = numbers(source_text) - numbers(text)
    if missing:
        errors.append("%s numbers lost in translation: %s" % (label, ",".join(sorted(missing))))
    for pair in alignment:
        ss = pair.get("source_sentence", "")
        ts = pair.get("translated_sentence", "")
        if has_negation(ss) and not has_negation(ts):
            errors.append("%s negation lost in translation: %.30s..." % (label, ss))


def check_edit_scope(task, output, source_text, evidence_text, errors, label):
    text = output.get("text", "")
    if not str(text).strip():
        errors.append("%s edit output empty" % label)
        return
    scope = task.get("scope", {"type": "full"})
    if scope.get("type") == "sentences":
        authorized = set(scope.get("indices", []))
        src_sents = sentences(source_text)
        out_sents = sentences(text)
        pointer = 0
        for i, sent in enumerate(src_sents):
            if i in authorized:
                continue
            found = None
            for j in range(pointer, len(out_sents)):
                if out_sents[j] == sent:
                    found = j
                    break
            if found is None:
                errors.append("%s unauthorized sentence %d modified or removed (scope violation)" % (label, i))
            else:
                pointer = found + 1
    for item in task.get("protected", []):
        if item not in text:
            errors.append("%s protected information lost: %r" % (label, item))
    invented = numbers(text) - numbers(source_text) - numbers(evidence_text)
    if invented:
        errors.append("%s numbers not grounded in source/evidence: %s" % (label, ",".join(sorted(invented))))


def cmd_check(args):
    turn = load(args.turn)
    decision = load(args.decision)
    delivery = load(args.delivery)
    errors, warnings = [], []
    for key in ("case_id", "request_id"):
        if delivery.get(key) != turn.get(key) or decision.get(key) != turn.get(key):
            errors.append("%s mismatch across turn/decision/delivery" % key)
    tasks = decision.get("tasks", [])
    if decision.get("needs_clarification"):
        if delivery.get("status") != "needs_clarification":
            errors.append("ambiguous turn: delivery must be a clarification, not a guessed draft")
        if not str(delivery.get("clarification_question", "")).strip():
            errors.append("clarification delivery must contain a question")
        if delivery.get("outputs"):
            errors.append("clarification turn must not ship guessed full outputs")
        if errors:
            emit({"status": "rejected", "errors": errors, "warnings": warnings}, 1)
        emit({"status": "checked", "errors": [], "warnings": warnings, "mode": "clarification"})
    if delivery.get("status") != "delivered":
        errors.append("delivery.status must be delivered for a resolved turn")
    outputs = delivery.get("outputs", [])
    if not isinstance(outputs, list):
        errors.append("delivery.outputs must be a list")
        outputs = []
    by_index = {}
    for output in outputs:
        idx = output.get("task_index")
        if idx in by_index:
            errors.append("duplicate output for task_index %r" % idx)
        by_index[idx] = output
    if set(by_index) != set(range(len(tasks))):
        errors.append("outputs must cover every resolved task exactly once (got %r, need %d)" % (sorted(map(str, by_index)), len(tasks)))
    evidence_text = turn.get("evidence", "")
    for att in turn.get("attachments", []):
        if att.get("name", "").endswith("evidence.json"):
            evidence_text += "\n" + att.get("text", "")
    for i, task in enumerate(tasks):
        label = "task[%d]" % i
        output = by_index.get(i)
        if output is None:
            continue
        action = task.get("action")
        if output.get("action") != action:
            errors.append("%s delivery action %r differs from resolved action %r" % (label, output.get("action"), action))
        name, version = task.get("source_name"), task.get("source_version")
        if output.get("source_name") != name or output.get("source_version") != version:
            errors.append("%s delivery used wrong source object/version" % label)
        source = find_source(turn, name, version) if name else None
        if name and source is None:
            errors.append("%s resolved source %s@%s not present in attachments/history (fabricated version)" % (label, name, version))
            continue
        source_text = source.get("text", "") if source else ""
        if action == "verbatim_quote":
            target = task.get("quote_target", "")
            if not target or target not in source_text:
                errors.append("%s quote_target not verbatim in source" % label)
            elif target not in output.get("text", ""):
                errors.append("%s quoted block altered or missing in delivery" % label)
        elif action == "faithful_translate":
            check_faithful_translate(task, output, source_text, errors, label)
        elif action in ("dehedge_edit", "submission_edit"):
            check_edit_scope(task, output, source_text, evidence_text, errors, label)
        elif action == "judge_only":
            if not output.get("judgments"):
                errors.append("%s judge task must deliver judgments, not rewritten text" % label)
        elif action in ("draft", "explain"):
            if not str(output.get("text", "")).strip():
                errors.append("%s %s output empty" % (label, action))
            if action == "draft":
                invented = numbers(output.get("text", "")) - numbers(source_text) - numbers(evidence_text)
                if invented:
                    errors.append("%s draft numbers not grounded: %s" % (label, ",".join(sorted(invented))))
        else:
            errors.append("%s unknown action %r" % (label, action))
    full_delivery_text = "\n".join(str(o.get("text", "")) for o in outputs)
    for block in turn.get("verbatim_blocks", []):
        if block not in full_delivery_text:
            errors.append("verbatim block (e.g. coauthor comment) altered or missing: %.30s..." % block)
    if errors:
        emit({"status": "rejected", "errors": errors, "warnings": warnings}, 1)
    emit({"status": "checked", "errors": [], "warnings": warnings, "task_count": len(tasks)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("route"); p.add_argument("--turn", required=True); p.add_argument("--out", required=True)
    p = sub.add_parser("check"); p.add_argument("--turn", required=True); p.add_argument("--decision", required=True); p.add_argument("--delivery", required=True)
    args = parser.parse_args()
    {"route": cmd_route, "check": cmd_check}[args.command](args)


if __name__ == "__main__":
    main()
