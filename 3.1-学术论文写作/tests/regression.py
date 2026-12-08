#!/usr/bin/env python3
"""Synthetic regression for material-grounded-paper-writing (3.1).

Positive and negative cases; all data invented here, no formal case answers.
"""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission" / "scripts" / "paperwrite.py"


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError("expected exit %d got %d: %s\n%s" % (expected, completed.returncode, completed.stdout, completed.stderr))
    return json.loads(completed.stdout)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def base_case():
    return {
        "case_id": "synthetic-paper-001",
        "materials": [
            {"id": "M1", "text": "实验记录：样品A在300 K下测得比容量为120 mAh/g，循环50次后容量保持率为88%。对照组样品B保持率为75%。未观察到明显的副反应峰。"},
            {"id": "M2", "text": "制备记录：样本量为12个电极片。测试环境湿度控制在40%。"},
        ],
        "references": [
            {"id": "R1", "authors": "Zhang et al.", "year": "2021",
             "title": "Capacity retention of layered cathodes", "journal": "J. Example Mater.",
             "doi": "10.0000/example.2021.001",
             "text": "Layered cathodes show capacity retention above 80% after 50 cycles at 300 K."},
        ],
        "required_sections": [
            {"id": "results", "title": "结果", "min_chars": 20},
            {"id": "methods", "title": "方法"},
        ],
        "locked_texts": ["数据可得性声明：原始数据可向通讯作者合理索取。"],
        "output_contract": {
            "type": "object",
            "required": ["case_id", "status", "manuscript", "uncertainties"],
            "properties": {
                "case_id": {"type": "string"},
                "status": {"type": "string", "enum": ["complete", "partial", "failed"]},
                "manuscript": {"type": "object"},
                "uncertainties": {"type": "array"},
            },
        },
    }


def base_manuscript():
    return {
        "case_id": "synthetic-paper-001",
        "status": "complete",
        "sections": [
            {"id": "results", "title": "结果",
             "text": "样品A在300 K下测得比容量为120 mAh/g，循环50次后容量保持率为88%，高于对照样品B的75%。已有研究表明层状正极在300 K下50次循环后保持率可超过80%（Zhang et al., 2021）。",
             "claims": [
                 {"id": "C1",
                  "text": "样品A在300 K下测得比容量为120 mAh/g，循环50次后容量保持率为88%，高于对照样品B的75%",
                  "evidence": [{"source_id": "M1", "quote": "样品A在300 K下测得比容量为120 mAh/g，循环50次后容量保持率为88%。对照组样品B保持率为75%。"}],
                  "citations": []},
                 {"id": "C2",
                  "text": "层状正极在300 K下50次循环后保持率可超过80%",
                  "evidence": [{"source_id": "R1", "quote": "Layered cathodes show capacity retention above 80% after 50 cycles at 300 K."}],
                  "citations": ["R1"]},
             ]},
            {"id": "methods", "title": "方法",
             "text": "共制备12个电极片，测试环境湿度控制在40%。数据可得性声明：原始数据可向通讯作者合理索取。",
             "claims": [
                 {"id": "C3", "text": "共制备12个电极片，测试环境湿度控制在40%",
                  "evidence": [{"source_id": "M2", "quote": "样本量为12个电极片。测试环境湿度控制在40%。"}],
                  "citations": []},
             ]},
        ],
        "open_issues": [],
        "uncertainties": [],
    }


def final_result(manuscript):
    return {"case_id": manuscript["case_id"], "status": manuscript["status"],
            "manuscript": copy.deepcopy(manuscript), "uncertainties": []}


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="reg31-", dir=ROOT) as tmp:
        work = Path(tmp)
        case_path = work / "case.json"
        write(case_path, base_case())
        indexed = run(["index", "--case", str(case_path), "--out", str(work / "w")])
        assert indexed["material_count"] == 2 and indexed["section_count"] == 2
        passed.append("index extracts full material/section inventory")

        inv_path = work / "w" / "inventory.json"
        man_path = work / "manuscript.json"
        write(man_path, base_manuscript())
        rejected = run(["check", "--inventory", str(inv_path), "--manuscript", str(man_path)], 1)
        assert any("not verified" in e for e in rejected["errors"])
        passed.append("unverified material inventory blocked")

        inventory = json.loads(inv_path.read_text(encoding="utf-8"))
        inventory["material_selection_verified"] = True
        write(inv_path, inventory)

        def check(man, expected=0, result=None):
            write(man_path, man)
            args = ["check", "--inventory", str(inv_path), "--manuscript", str(man_path)]
            if result is not None:
                rp = work / "result.json"
                write(rp, result)
                args += ["--result", str(rp)]
            return run(args, expected)

        good = base_manuscript()
        checked = check(good, 0, final_result(good))
        assert checked["status"] == "checked" and checked["claim_count"] == 3
        passed.append("fully grounded manuscript with citations passes")

        bad = base_manuscript()
        bad["sections"] = bad["sections"][:1]
        rejected = check(bad, 1)
        assert any("required section missing: methods" in e for e in rejected["errors"])
        passed.append("missing required section rejected")

        bad = base_manuscript()
        bad["sections"][0]["text"] = "待补充"
        rejected = check(bad, 1)
        assert any("placeholder" in e for e in rejected["errors"])
        passed.append("placeholder section rejected")

        bad = base_manuscript()
        bad["sections"][0]["text"] = bad["sections"][0]["text"].replace("88%", "92%")
        bad["sections"][0]["claims"][0]["text"] = bad["sections"][0]["claims"][0]["text"].replace("88%", "92%")
        rejected = check(bad, 1)
        assert any("numbers absent from cited sources" in e for e in rejected["errors"])
        passed.append("fabricated number rejected")

        bad = base_manuscript()
        bad["sections"][0]["claims"][0]["evidence"][0]["quote"] = "容量保持率为99%。"
        rejected = check(bad, 1)
        assert any("not verbatim" in e for e in rejected["errors"])
        passed.append("fabricated evidence quote rejected")

        bad = base_manuscript()
        bad["sections"][0]["claims"][1]["citations"] = ["R9"]
        rejected = check(bad, 1)
        assert any("unknown reference R9" in e for e in rejected["errors"])
        passed.append("unknown citation rejected")

        bad = base_manuscript()
        bad["sections"][0]["claims"][1]["evidence"] = [
            {"source_id": "M1", "quote": "未观察到明显的副反应峰。"}]
        rejected = check(bad, 1)
        assert any("lacks a verbatim evidence quote from that reference" in e for e in rejected["errors"])
        passed.append("decorative citation without support rejected")

        bad = base_manuscript()
        bad["sections"][1]["text"] = bad["sections"][1]["text"].replace("合理索取", "公开下载")
        rejected = check(bad, 1)
        assert any("locked text altered" in e for e in rejected["errors"])
        passed.append("locked text modification rejected")

        bad = base_manuscript()
        bad["open_issues"] = ["图注编号待确认"]
        rejected = check(bad, 1)
        assert any("cannot be marked complete" in e for e in rejected["errors"])
        bad = base_manuscript()
        bad["status"] = "partial"
        rejected = check(bad, 1)
        assert any("partial status must list" in e for e in rejected["errors"])
        passed.append("dishonest status rejected (complete-with-issues, partial-without-issues)")

        bad = base_manuscript()
        bad["sections"][0]["claims"][0]["text"] = "样品A的保持率达到99%"
        rejected = check(bad, 1)
        assert any("does not appear verbatim" in e for e in rejected["errors"])
        passed.append("claim not present in section body rejected")

        empty_case = base_case()
        empty_case["case_id"] = "synthetic-empty-001"
        empty_case["materials"] = []
        empty_case["references"] = []
        empty_case["required_sections"] = []
        empty_case["locked_texts"] = []
        write(work / "empty-case.json", empty_case)
        run(["index", "--case", str(work / "empty-case.json"), "--out", str(work / "e")])
        empty_inv = work / "e" / "inventory.json"
        inv = json.loads(empty_inv.read_text(encoding="utf-8"))
        inv["material_selection_verified"] = True
        write(empty_inv, inv)
        empty_man = {"case_id": "synthetic-empty-001", "status": "complete",
                     "sections": [], "open_issues": [], "uncertainties": ["输入未要求任何章节"]}
        write(work / "empty-man.json", empty_man)
        run(["check", "--inventory", str(empty_inv), "--manuscript", str(work / "empty-man.json")])
        passed.append("empty input yields honest valid empty delivery")

        good = base_manuscript()
        write(man_path, good)
        args = ["check", "--inventory", str(inv_path), "--manuscript", str(man_path)]
        first = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        second = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        assert hashlib.sha256(first.encode()).hexdigest() == hashlib.sha256(second.encode()).hexdigest()
        passed.append("repeat check byte-identical")

        bad_result = final_result(base_manuscript())
        del bad_result["uncertainties"]
        rejected = check(base_manuscript(), 1, bad_result)
        assert any("missing required field" in e for e in rejected["errors"])
        passed.append("output contract missing field rejected")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
