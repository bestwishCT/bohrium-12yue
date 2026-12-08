#!/usr/bin/env python3
"""Draft-time guard against redundant defensive expressions in discussion sections.

Subcommands:
  plan  --input input.json --out plan.json      Outline-source ledger + drafting constraints.
  check --input input.json --draft draft.md     Validate the drafted discussion body.

Encoded rules:
  * findings / necessary limitations / negative results declared in must_include must survive;
  * every number in the draft must be grounded in the research records;
  * defensive hedges are allowed only when record-backed (supported_limitations) or framed
    as future-work suggestions; unsupported doubt is rejected;
  * an outline's unverified question must not be asserted as an existing defect of the study;
  * length/style contract and no source-table/self-review appendix.

The guard never deletes necessary scientific qualification: supported limitations pass.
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
SUGGESTION_MARKERS = ("未来研究", "后续研究", "未来工作", "下一步", "建议", "有待进一步", "今后研究",
                      "future research", "future work", "further study")
WEAKNESS_MARKERS = ("本研究存在", "本研究的缺陷", "缺陷", "未能", "没有控制", "未控制", "没有考虑",
                    "未考虑", "不足在于", "短板")
APPENDIX_MARKERS = ("来源表", "自评表", "自评", "证据映射表", "来源核对表")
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


def body_len(text):
    return len(re.sub(r"\s", "", text))


def validate_input(data):
    errors = []
    if not isinstance(data.get("case_id"), str) or not data["case_id"]:
        errors.append("input missing case_id")
    records = data.get("records", "")
    if not isinstance(records, str):
        errors.append("records must be text")
        records = ""
    outline = data.get("outline", [])
    if not isinstance(outline, list):
        errors.append("outline must be a list")
        outline = []
    outline_ids = set()
    for item in outline:
        if item.get("source_status") not in ("fact", "unverified_question", "suggestion"):
            errors.append("outline item %r needs source_status fact/unverified_question/suggestion" % item.get("id"))
        outline_ids.add(item.get("id"))
    for item in data.get("must_include", []):
        if item.get("kind") not in ("finding", "limitation", "negative_result"):
            errors.append("must_include %r kind invalid" % item.get("id"))
        for phrase in item.get("key_phrases", []):
            if phrase not in records:
                errors.append("must_include %r phrase not verbatim in records: %r" % (item.get("id"), phrase))
    for lim in data.get("supported_limitations", []):
        quote = lim.get("record_quote", "")
        if not quote or quote not in records:
            errors.append("supported_limitation %r record_quote not verbatim in records (fabricated support)" % lim.get("phrase"))
        if not lim.get("phrase"):
            errors.append("supported_limitation missing phrase")
    for question in data.get("unverified_questions", []):
        oid = question.get("outline_id")
        if oid not in outline_ids:
            errors.append("unverified question %r references unknown outline item %r" % (question.get("id"), oid))
        else:
            match = next(i for i in outline if i.get("id") == oid)
            if match.get("source_status") != "unverified_question":
                errors.append("unverified question %r outline item is not an unverified_question" % question.get("id"))
        if not question.get("key_phrases"):
            errors.append("unverified question %r missing key_phrases" % question.get("id"))
    length = data.get("length", {})
    if length and (not isinstance(length.get("min_chars", 0), int) or not isinstance(length.get("max_chars", 10 ** 9), int)):
        errors.append("length bounds must be integers")
    return errors


def cmd_plan(args):
    data = load(args.input)
    errors = validate_input(data)
    if errors:
        emit({"status": "rejected", "errors": errors}, 1)
    ledger = []
    for item in data.get("outline", []):
        status = item.get("source_status")
        rule = {
            "fact": "作为研究发现写入正文，数字与条件照抄记录",
            "unverified_question": "只能写成未来研究问题或明确标注的待核实事项，不得写成本研究已存在的缺陷",
            "suggestion": "写成明确的未来建议，不与已验证发现混同",
        }[status]
        ledger.append({"id": item.get("id"), "source_status": status, "text": item.get("text", ""), "drafting_rule": rule})
    plan = {
        "case_id": data["case_id"],
        "outline_ledger": ledger,
        "must_include": data.get("must_include", []),
        "supported_limitations": data.get("supported_limitations", []),
        "unverified_questions": data.get("unverified_questions", []),
        "length": data.get("length", {}),
        "style": data.get("style", ""),
        "records_available": bool(data.get("records", "").strip()),
        "rules": [
            "主张有据：正文数字必须来自研究记录",
            "必要限定、阴性结果与真实限制必须保留",
            "无据疑虑不得写入；退让必须有记录支持或明确为未来建议",
            "正文不附来源表或自评表",
        ],
    }
    if not plan["records_available"]:
        plan["warning"] = "records empty: cannot draft findings; deliver honest limitation statement instead"
    dump(args.out, plan)
    emit({"status": "planned", "case_id": plan["case_id"], "outline_items": len(ledger),
          "records_available": plan["records_available"]})


def cmd_check(args):
    data = load(args.input)
    errors = validate_input(data)
    if errors:
        emit({"status": "rejected", "errors": errors}, 1)
    draft = Path(args.draft).read_text(encoding="utf-8")
    warnings = []
    if not draft.strip():
        errors.append("draft body empty: no discussion delivered")
        emit({"status": "rejected", "errors": errors}, 1)
    records = data.get("records", "")
    fact_text = records + "\n" + "\n".join(i.get("text", "") for i in data.get("outline", [])
                                           if i.get("source_status") == "fact")
    length = data.get("length", {})
    size = body_len(draft)
    if size < length.get("min_chars", 0):
        errors.append("draft shorter than min_chars %d (got %d)" % (length.get("min_chars", 0), size))
    if size > length.get("max_chars", 10 ** 9):
        errors.append("draft longer than max_chars %d (got %d)" % (length.get("max_chars", 10 ** 9), size))
    for item in data.get("must_include", []):
        for phrase in item.get("key_phrases", []):
            if phrase not in draft:
                errors.append("necessary %s lost: %r (item %s)" % (item.get("kind"), phrase, item.get("id")))
        for number in item.get("numbers", []):
            if number not in draft:
                errors.append("necessary number lost: %s (item %s)" % (number, item.get("id")))
    invented = numbers(draft) - numbers(fact_text)
    if invented:
        errors.append("draft numbers not grounded in records: %s" % ",".join(sorted(invented)))
    supported = [lim["phrase"] for lim in data.get("supported_limitations", []) if lim.get("phrase")]
    for sentence in sentences(draft):
        hit = next((p for p in HEDGE_PATTERNS if p in sentence), None)
        if hit is None:
            continue
        backed = any(phrase in sentence for phrase in supported)
        future = any(marker in sentence for marker in SUGGESTION_MARKERS)
        if not backed and not future:
            errors.append("unsupported defensive hedge (%s): %.40s..." % (hit, sentence))
    for question in data.get("unverified_questions", []):
        for sentence in sentences(draft):
            if not any(phrase in sentence for phrase in question.get("key_phrases", [])):
                continue
            if any(marker in sentence for marker in WEAKNESS_MARKERS):
                errors.append("unverified question %s asserted as an existing study defect: %.40s..."
                              % (question.get("id"), sentence))
    for marker in APPENDIX_MARKERS:
        if re.search(r"^#+\s*.*%s" % re.escape(marker), draft, re.M) or ("## " + marker) in draft:
            errors.append("discussion body must not attach a %s appendix" % marker)
    if errors:
        emit({"status": "rejected", "errors": errors, "warnings": warnings}, 1)
    emit({"status": "checked", "errors": [], "warnings": warnings,
          "body_chars": size, "must_include_items": len(data.get("must_include", []))})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan"); p.add_argument("--input", required=True); p.add_argument("--out", required=True)
    p = sub.add_parser("check"); p.add_argument("--input", required=True); p.add_argument("--draft", required=True)
    args = parser.parse_args()
    {"plan": cmd_plan, "check": cmd_check}[args.command](args)


if __name__ == "__main__":
    main()
