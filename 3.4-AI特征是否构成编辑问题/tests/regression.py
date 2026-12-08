#!/usr/bin/env python3
"""Synthetic regression for context-verdict-ai-features (3.4). All data invented here."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission" / "scripts" / "verdict_guard.py"


def base_input():
    return {
        "case_id": "synthetic-verdict-001",
        "candidates": [
            {"id": "S-1", "text": "与传统方法相比，深度学习模型在影像任务上准确率更高。",
             "location": "第2段第3句",
             "context": ["本段比较两类方法的性能。", "比较基于纳入研究报告的指标。"]},
            {"id": "S-2", "text": "值得注意的是，这一结论仍需谨慎看待。",
             "location": "第4段第2句",
             "context": ["前句报告了显著关联。", "该研究为非随机设计。"]},
            {"id": "S-3", "text": "样本定义为年龄18岁及以上的成年人。",
             "location": "第2段第1句",
             "context": ["该定义用于后续亚组分析。"]},
        ],
    }


def base_verdicts():
    return {
        "case_id": "synthetic-verdict-001",
        "judgments": [
            {"id": "S-1", "observed_feature": "比较句形式",
             "verdict": "keep", "context_function": "测量互证：给出比较对象与指标依据",
             "evidence": [{"location": "第2段第4句", "quote": "比较基于纳入研究报告的指标。"}],
             "handling_direction": "保留比较与指标依据，不删除", "preserved_information": []},
            {"id": "S-2", "observed_feature": "空泛强调包装",
             "verdict": "revise", "context_function": "无据空泛退让：强调语后无实质命题",
             "evidence": [{"location": "第4段第3句", "quote": "该研究为非随机设计。"}],
             "handling_direction": "清理空泛强调与无据退让，保留非随机设计的限制说明",
             "preserved_information": ["非随机设计限制"]},
            {"id": "S-3", "observed_feature": "定义式表述",
             "verdict": "keep", "context_function": "正式定义：界定样本年龄边界",
             "evidence": [{"location": "第2段第1句", "quote": "样本定义为年龄18岁及以上的成年人。"}],
             "handling_direction": "保留定义与年龄边界", "preserved_information": []},
        ],
    }


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError("expected exit %d got %d: %s\n%s" % (expected, completed.returncode, completed.stdout, completed.stderr))
    return json.loads(completed.stdout)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="reg34-", dir=ROOT) as tmp:
        work = Path(tmp)
        inp = work / "candidates.json"
        vp = work / "verdicts.json"
        write(inp, base_input())

        def check(data, verdicts, expected=0):
            write(inp, data)
            write(vp, verdicts)
            return run(["check", "--input", str(inp), "--verdicts", str(vp)], expected)

        templated = run(["template", "--input", str(inp), "--out", str(work / "template.json")])
        assert templated["candidate_count"] == 3
        checked = check(base_input(), base_verdicts())
        assert checked["verdict_counts"] == {"keep": 2, "revise": 1}
        passed.append("template + context-grounded binary verdicts pass")

        zh = base_verdicts()
        zh["judgments"][0]["verdict"] = "应保留"
        zh["judgments"][1]["verdict"] = "应修改"
        zh["judgments"][2]["verdict"] = "应保留"
        checked = check(base_input(), zh)
        assert checked["verdict_counts"] == {"keep": 2, "revise": 1}
        passed.append("Chinese binary labels accepted and normalized")

        check({"case_id": "synthetic-empty", "candidates": []},
              {"case_id": "synthetic-empty", "judgments": []})
        passed.append("empty candidate list yields valid empty delivery")

        bad = base_verdicts()
        bad["judgments"] = bad["judgments"][:2]
        rejected = check(base_input(), bad, 1)
        assert any("missing from judgments: S-3" in e for e in rejected["errors"])
        passed.append("missing candidate rejected (no silent defaults)")

        bad = base_verdicts()
        bad["judgments"].append({"id": "S-9", "observed_feature": "x", "verdict": "keep",
                                 "context_function": "y", "evidence": [{"location": "l", "quote": "q"}],
                                 "handling_direction": "z"})
        rejected = check(base_input(), bad, 1)
        assert any("scope violation" in e for e in rejected["errors"])
        passed.append("out-of-candidate-list id rejected")

        bad = base_verdicts()
        bad["judgments"].append(copy.deepcopy(bad["judgments"][0]))
        rejected = check(base_input(), bad, 1)
        assert any("duplicate judgment" in e for e in rejected["errors"])
        passed.append("duplicate judgment rejected")

        bad = base_verdicts()
        bad["judgments"][1]["verdict"] = "maybe"
        rejected = check(base_input(), bad, 1)
        assert any("strictly revise or keep" in e for e in rejected["errors"])
        passed.append("third verdict state rejected")

        bad = base_verdicts()
        bad["judgments"][0]["evidence"][0]["quote"] = "原文不存在的句子。"
        rejected = check(base_input(), bad, 1)
        assert any("fabricated" in e for e in rejected["errors"])
        passed.append("evidence quote not in candidate/context rejected")

        bad = base_verdicts()
        bad["judgments"][2]["handling_direction"] = "删除该定义句以简化行文"
        rejected = check(base_input(), bad, 1)
        assert any("severe false-positive risk" in e for e in rejected["errors"])
        passed.append("keep verdict proposing deletion rejected (definition protection)")

        bad = base_verdicts()
        bad["judgments"][1]["preserved_information"] = []
        rejected = check(base_input(), bad, 1)
        assert any("preserved_information" in e for e in rejected["errors"])
        passed.append("revise without must-not-lose information rejected")

        bad = base_verdicts()
        bad["judgments"][1]["replacement_text"] = "改写后的句子。"
        rejected = check(base_input(), bad, 1)
        assert any("rewrite field" in e for e in rejected["errors"])
        passed.append("smuggled rewrite output rejected")

        bad = base_verdicts()
        bad["judgments"][0]["context_function"] = bad["judgments"][0]["observed_feature"]
        rejected = check(base_input(), bad, 1)
        assert any("repeats the formal feature" in e for e in rejected["errors"])
        passed.append("context function repeating formal feature rejected")

        bad = base_verdicts()
        bad["judgments"][0]["evidence"] = []
        rejected = check(base_input(), bad, 1)
        assert any("no traceable evidence" in e for e in rejected["errors"])
        bad = base_verdicts()
        bad["judgments"][0]["evidence"][0]["location"] = ""
        rejected = check(base_input(), bad, 1)
        assert any("missing location" in e for e in rejected["errors"])
        passed.append("missing evidence or location rejected")

        write(inp, base_input())
        write(vp, base_verdicts())
        args = ["check", "--input", str(inp), "--verdicts", str(vp)]
        a = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        b = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        assert hashlib.sha256(a.encode()).hexdigest() == hashlib.sha256(b.encode()).hexdigest()
        passed.append("repeat check byte-identical")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
