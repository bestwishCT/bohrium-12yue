#!/usr/bin/env python3
"""Synthetic regression for redundant-defense-removal (3.6). All data invented here."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission" / "scripts" / "dehedge_guard.py"

P0 = "引言：本研究评估阅读干预的效果。"
P1 = "干预组成绩平均提高12分，对照组无显著变化（阴性结果）。本研究为非随机设计，样本量为40。由于非随机设计，对结果的因果解释仍需谨慎。"
P2 = "不能排除其他未知因素的影响，读者应对结果继续存疑。所有情况下该结论都适用，但这一说法需要谨慎对待。"
P3 = "致谢：感谢参与者。"
D1 = "不能排除其他未知因素的影响，读者应对结果继续存疑。"
D2 = "所有情况下该结论都适用，但这一说法需要谨慎对待。"
RECORDS = ("研究记录：本研究为非随机设计，样本量为40。干预组阅读成绩平均提高12分，"
           "对照组无显著变化（阴性结果）。记录未报告对其他混杂因素的测量。")


def base_input():
    return {
        "case_id": "synthetic-dehedge-001",
        "records": RECORDS,
        "original": "\n\n".join([P0, P1, P2, P3]),
        "authorized_paragraphs": [1, 2],
        "locked_segments": ["致谢：感谢参与者。", "样本量为40"],
        "protected": [
            {"id": "P1", "kind": "negative_result", "text": "对照组无显著变化（阴性结果）"},
            {"id": "P2", "kind": "qualifier", "text": "非随机设计"},
            {"id": "P3", "kind": "limitation", "text": "样本量为40"},
        ],
        "supported_limitations": [{"phrase": "非随机设计", "record_quote": "本研究为非随机设计"}],
        "redundant_targets": [{"id": "D1", "text": D1}, {"id": "D2", "text": D2}],
    }


def base_result():
    return {
        "case_id": "synthetic-dehedge-001",
        "result": {"text": "\n\n".join([P0, P1, P3])},
        "evidence": {"changes": [
            {"id": "CH1", "original_quote": D1, "revised_quote": "", "record_basis": None,
             "reason": "记录未报告这些干扰因素，删除无据疑虑"},
            {"id": "CH2", "original_quote": D2, "revised_quote": "", "record_basis": None,
             "reason": "先设立再否认的空泛退让，删除"},
        ]},
        "status": "complete",
        "uncertainties": [],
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
    with tempfile.TemporaryDirectory(prefix="reg36-", dir=ROOT) as tmp:
        work = Path(tmp)
        inp = work / "input.json"
        rp = work / "result.json"
        write_json(inp, base_input())

        def check(data, result, expected=0):
            write_json(inp, data)
            write_json(rp, result)
            return run(["check", "--input", str(inp), "--result", str(rp)], expected)

        scanned = run(["scan", "--input", str(inp), "--out", str(work / "findings.json")])
        assert scanned["hedge_count"] == 2 and scanned["unsupported_hedges"] == 1
        findings = json.loads((work / "findings.json").read_text(encoding="utf-8"))
        backed = [h for h in findings["hedges"] if h["backed"]]
        assert backed and backed[0]["support_phrase"] == "非随机设计"
        assert findings["strawman_candidates"] and findings["strawman_candidates"][0]["paragraph"] == 2
        passed.append("scan separates record-backed limits from unsupported hedges and strawman")

        checked = check(base_input(), base_result())
        assert checked["status"] == "checked" and checked["change_count"] == 2 and checked["kept_unchanged"] is False
        passed.append("minimal revision with verbatim change log passes")

        bad = base_result()
        bad["result"]["text"] = ""
        rejected = check(base_input(), bad, 1)
        assert any("result.text empty" in e for e in rejected["errors"])
        passed.append("empty revised manuscript rejected")

        bad = base_result()
        bad["result"]["text"] = bad["result"]["text"].replace("，对照组无显著变化（阴性结果）", "")
        rejected = check(base_input(), bad, 1)
        assert any("necessary negative_result lost" in e for e in rejected["errors"])
        passed.append("negative result deletion rejected")

        bad = base_result()
        bad["result"]["text"] = bad["result"]["text"].replace("非随机设计", "随机设计")
        rejected = check(base_input(), bad, 1)
        assert any("necessary qualifier lost" in e for e in rejected["errors"])
        passed.append("necessary design qualifier deletion rejected")

        bad = base_result()
        bad["result"]["text"] = bad["result"]["text"].replace(P0, "引言：本研究评估写作干预的效果。")
        rejected = check(base_input(), bad, 1)
        assert any("out-of-scope paragraph 0" in e for e in rejected["errors"])
        passed.append("unauthorized paragraph modification rejected")

        bad = base_result()
        bad["result"]["text"] = bad["result"]["text"].replace("样本量为40", "样本量为50")
        rejected = check(base_input(), bad, 1)
        assert any("locked segment altered" in e for e in rejected["errors"])
        passed.append("locked segment modification rejected")

        bad = base_result()
        bad["result"]["text"] = bad["result"]["text"].replace(P1, P1 + "亚组提高15分。")
        rejected = check(base_input(), bad, 1)
        assert any("not grounded" in e for e in rejected["errors"])
        passed.append("fabricated number rejected")

        bad = base_result()
        bad["result"]["text"] = bad["result"]["text"].replace(P1, P1 + "不能排除其他未知因素的影响。")
        rejected = check(base_input(), bad, 1)
        assert any("new unsupported defensive hedge" in e for e in rejected["errors"])
        passed.append("newly added unsupported hedge rejected")

        bad = base_result()
        bad["evidence"]["changes"][0]["record_basis"] = "记录中不存在的句子"
        rejected = check(base_input(), bad, 1)
        assert any("fabricated evidence" in e for e in rejected["errors"])
        passed.append("fabricated record basis rejected")

        bad = base_result()
        bad["evidence"]["changes"][0]["original_quote"] = "原稿中不存在的句子"
        rejected = check(base_input(), bad, 1)
        assert any("original_quote not verbatim" in e for e in rejected["errors"])
        passed.append("fabricated change quote rejected")

        bad = base_result()
        bad["result"]["text"] = "\n\n".join([P0, P1, P2, P3])
        rejected = check(base_input(), bad, 1)
        assert any("still present" in e for e in rejected["errors"])
        passed.append("confirmed redundant expression retained rejected")

        bad = base_result()
        bad["evidence"]["changes"] = bad["evidence"]["changes"][:1]
        rejected = check(base_input(), bad, 1)
        assert any("not covered by any change entry" in e for e in rejected["errors"])
        passed.append("removal without change-log coverage rejected")

        clean_input = base_input()
        clean_input["original"] = "\n\n".join([P0, P1, P3])
        clean_input["redundant_targets"] = []
        clean_input["authorized_paragraphs"] = [1]
        clean_result = base_result()
        clean_result["result"]["text"] = clean_input["original"]
        clean_result["evidence"]["changes"] = []
        checked = check(clean_input, clean_result)
        assert checked["kept_unchanged"] is True
        passed.append("already-accurate manuscript kept unchanged accepted")

        bad = base_result()
        bad["status"] = "partial"
        bad["uncertainties"] = []
        rejected = check(base_input(), bad, 1)
        assert any("partial status must list" in e for e in rejected["errors"])
        passed.append("partial status without limits rejected")

        write_json(inp, base_input())
        write_json(rp, base_result())
        args = ["check", "--input", str(inp), "--result", str(rp)]
        a = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        b = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        assert hashlib.sha256(a.encode()).hexdigest() == hashlib.sha256(b.encode()).hexdigest()
        passed.append("repeat check byte-identical")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
