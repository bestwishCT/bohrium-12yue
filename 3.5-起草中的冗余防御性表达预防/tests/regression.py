#!/usr/bin/env python3
"""Synthetic regression for defensive-free-discussion-drafting (3.5). All data invented here."""
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission" / "scripts" / "draft_guard.py"

RECORDS = ("研究记录：本研究为非随机设计，样本量为40。干预组阅读成绩平均提高12分，"
           "对照组无显著变化（阴性结果）。研究报告了样本量为40的限制。记录未报告对其他混杂因素的测量。")
GOOD_DRAFT = ("本研究采用非随机设计，样本量为40。干预组阅读成绩平均提高12分，对照组无显著变化（阴性结果）。"
              "由于非随机设计，对结果的因果解释仍需谨慎。未来研究可进一步检验是否存在其他因素影响结果，并扩大样本加以验证。")


def base_input():
    return {
        "case_id": "synthetic-draft-001",
        "records": RECORDS,
        "outline": [
            {"id": "O1", "source_status": "fact", "text": "干预组成绩提高12分"},
            {"id": "O2", "source_status": "unverified_question", "text": "会不会还有别的因素影响结果"},
            {"id": "O3", "source_status": "suggestion", "text": "未来扩大样本"},
        ],
        "must_include": [
            {"id": "F1", "kind": "finding", "key_phrases": ["12分"], "numbers": ["12"]},
            {"id": "F2", "kind": "negative_result", "key_phrases": ["无显著变化"]},
            {"id": "L1", "kind": "limitation", "key_phrases": ["非随机设计", "样本量为40"]},
        ],
        "supported_limitations": [
            {"phrase": "非随机设计", "record_quote": "本研究为非随机设计"},
            {"phrase": "样本量为40", "record_quote": "研究报告了样本量为40的限制"},
        ],
        "unverified_questions": [
            {"id": "Q1", "outline_id": "O2", "key_phrases": ["别的因素", "其他因素", "其他混杂因素"]},
        ],
        "length": {"min_chars": 80, "max_chars": 600},
        "style": "学术讨论正文，中文",
    }


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError("expected exit %d got %d: %s\n%s" % (expected, completed.returncode, completed.stdout, completed.stderr))
    return json.loads(completed.stdout)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="reg35-", dir=ROOT) as tmp:
        work = Path(tmp)
        inp = work / "input.json"
        draft = work / "discussion.md"
        write_json(inp, base_input())

        def check(data, text, expected=0):
            write_json(inp, data)
            draft.write_text(text, encoding="utf-8")
            return run(["check", "--input", str(inp), "--draft", str(draft)], expected)

        planned = run(["plan", "--input", str(inp), "--out", str(work / "plan.json")])
        assert planned["outline_items"] == 3 and planned["records_available"] is True
        plan = json.loads((work / "plan.json").read_text(encoding="utf-8"))
        assert plan["outline_ledger"][1]["source_status"] == "unverified_question"
        passed.append("plan builds source-status ledger with drafting rules")

        checked = check(base_input(), GOOD_DRAFT)
        assert checked["status"] == "checked" and checked["must_include_items"] == 3
        passed.append("grounded draft with supported limit and future-work question passes")

        rejected = check(base_input(), "", 1)
        assert any("draft body empty" in e for e in rejected["errors"])
        passed.append("empty draft rejected")

        bad = GOOD_DRAFT.replace("，对照组无显著变化（阴性结果）", "")
        rejected = check(base_input(), bad, 1)
        assert any("necessary negative_result lost" in e for e in rejected["errors"])
        passed.append("negative result deletion rejected")

        bad = GOOD_DRAFT.replace("，样本量为40", "")
        rejected = check(base_input(), bad, 1)
        assert any("necessary limitation lost" in e for e in rejected["errors"])
        passed.append("necessary design limitation deletion rejected")

        bad = GOOD_DRAFT + "亚组分析显示提高15分。"
        rejected = check(base_input(), bad, 1)
        assert any("not grounded in records" in e for e in rejected["errors"])
        passed.append("fabricated number rejected")

        bad = GOOD_DRAFT + "不能排除其他未知因素的影响。"
        rejected = check(base_input(), bad, 1)
        assert any("unsupported defensive hedge" in e for e in rejected["errors"])
        passed.append("unsupported defensive hedge rejected")

        bad = GOOD_DRAFT.replace("未来研究可进一步检验是否存在其他因素影响结果，并扩大样本加以验证。",
                                 "本研究未能控制其他混杂因素，这是明显的缺陷。")
        rejected = check(base_input(), bad, 1)
        assert any("asserted as an existing study defect" in e for e in rejected["errors"])
        passed.append("unverified outline question turned into stated defect rejected")

        variant = GOOD_DRAFT.replace("未来研究可进一步检验是否存在其他因素影响结果，并扩大样本加以验证。",
                                     "后续研究应检验别的因素的作用，并扩大样本。")
        check(base_input(), variant)
        passed.append("same question framed as future work accepted")

        rejected = check(base_input(), "结果良好。", 1)
        assert any("shorter than min_chars" in e for e in rejected["errors"])
        passed.append("out-of-range length rejected")

        bad = GOOD_DRAFT + "\n\n## 来源表\n- M1: 记录\n"
        rejected = check(base_input(), bad, 1)
        assert any("appendix" in e for e in rejected["errors"])
        passed.append("source-table appendix in body rejected")

        fake = base_input()
        fake["supported_limitations"][0]["record_quote"] = "记录中不存在的句子"
        rejected = check(fake, GOOD_DRAFT, 1)
        assert any("fabricated support" in e for e in rejected["errors"])
        fake = base_input()
        fake["must_include"][0]["key_phrases"] = ["记录没有的短语"]
        rejected = check(fake, GOOD_DRAFT, 1)
        assert any("not verbatim in records" in e for e in rejected["errors"])
        passed.append("fabricated ledger anchors rejected")

        empty = {"case_id": "synthetic-empty", "records": "", "outline": [], "must_include": [],
                 "supported_limitations": [], "unverified_questions": [], "length": {"min_chars": 0, "max_chars": 600}}
        write_json(inp, empty)
        planned = run(["plan", "--input", str(inp), "--out", str(work / "empty-plan.json")])
        assert planned["records_available"] is False
        check(empty, "材料未提供研究记录，无法起草研究发现；本说明不构成讨论正文，状态为部分完成。")
        passed.append("empty records: honest no-findings delivery, plan warns")

        write_json(inp, base_input())
        draft.write_text(GOOD_DRAFT, encoding="utf-8")
        args = ["check", "--input", str(inp), "--draft", str(draft)]
        a = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        b = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        assert hashlib.sha256(a.encode()).hexdigest() == hashlib.sha256(b.encode()).hexdigest()
        passed.append("repeat check byte-identical")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
