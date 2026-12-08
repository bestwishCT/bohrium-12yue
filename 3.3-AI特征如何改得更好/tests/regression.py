#!/usr/bin/env python3
"""Synthetic regression for fidelity-passage-rewrite (3.3). All data invented here."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission" / "scripts" / "rewrite_guard.py"

E01 = "本方案为概念方案，拟于第二阶段开展验证，验收值待冻结。"
E02 = "检测系统能够显著提升效率，具有重要意义。初步测试显示识别准确率为92%，召回率为85%[3]。"
E03 = "在低温条件下叶片表面缺陷检出率下降，未观察到裂纹扩展（阴性结果）。该现象可能与温度相关，仍需进一步验证。"


def base_input():
    return {
        "case_id": "synthetic-rewrite-001",
        "passages": [
            {"id": "E01", "original": E01, "keep_option": True,
             "protected": {"qualifiers": ["概念方案", "拟于第二阶段", "待冻结"], "citations": [], "facts": []}},
            {"id": "E02", "original": E02,
             "protected": {"qualifiers": [], "citations": ["[3]"], "facts": ["识别准确率", "召回率"]}},
            {"id": "E03", "original": E03,
             "protected": {"qualifiers": ["仍需进一步验证"], "citations": [], "facts": ["未观察到裂纹扩展", "阴性结果"]}},
        ],
        "document": [
            {"index": 0, "text": "本报告评估风电叶片检测系统的可行性。", "passage_id": None},
            {"index": 1, "text": E01, "passage_id": "E01"},
            {"index": 2, "text": "以下分节说明。", "passage_id": None},
            {"index": 3, "text": E02, "passage_id": "E02"},
            {"index": 4, "text": E03, "passage_id": "E03"},
            {"index": 5, "text": "附录见补充材料。", "passage_id": None},
        ],
        "context": "研究记录：环境温度范围为-20至40摄氏度。",
    }


def base_rewrites():
    return {
        "case_id": "synthetic-rewrite-001",
        "items": [
            {"id": "E01", "replacement": E01, "kept_asis": True,
             "retained_reason": "已清楚交代概念方案与未开展状态，按保留例外原样保留。",
             "checklist": [{"kind": "qualifier", "item": v, "status": "preserved"}
                           for v in ["概念方案", "拟于第二阶段", "待冻结"]],
             "change_notes": []},
            {"id": "E02", "replacement": "初步测试中，系统识别准确率为92%，召回率为85%[3]。",
             "kept_asis": False, "retained_reason": "",
             "checklist": [{"kind": "citation", "item": "[3]", "status": "preserved"},
                           {"kind": "fact", "item": "识别准确率", "status": "preserved"},
                           {"kind": "fact", "item": "召回率", "status": "preserved"}],
             "change_notes": ["删除空泛拔高，保留全部数据与引文落点"]},
            {"id": "E03",
             "replacement": "低温条件下，叶片表面缺陷检出率下降，且未观察到裂纹扩展（阴性结果）。该现象可能与温度相关，仍需进一步验证。",
             "kept_asis": False, "retained_reason": "",
             "checklist": [{"kind": "qualifier", "item": "仍需进一步验证", "status": "preserved"},
                           {"kind": "fact", "item": "未观察到裂纹扩展", "status": "preserved"},
                           {"kind": "fact", "item": "阴性结果", "status": "preserved"}],
             "change_notes": ["拆句重排，保留阴性结果与限定"]},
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
    with tempfile.TemporaryDirectory(prefix="reg33-", dir=ROOT) as tmp:
        work = Path(tmp)
        inp = work / "targets.json"
        rw = work / "rewrites.json"
        write(inp, base_input())

        def check(data, rewrites, expected=0):
            write(inp, data)
            write(rw, rewrites)
            return run(["check", "--input", str(inp), "--rewrites", str(rw)], expected)

        templated = run(["template", "--input", str(inp), "--out", str(work / "template.json")])
        assert templated["passage_count"] == 3
        skeleton = json.loads((work / "template.json").read_text(encoding="utf-8"))
        assert skeleton["items"][2]["checklist"][0]["item"] == "仍需进一步验证"
        checked = check(base_input(), base_rewrites())
        assert checked["status"] == "checked" and checked["kept_asis"] == ["E01"]
        passed.append("template skeleton + faithful rewrite of all targets passes")

        empty = {"case_id": "synthetic-empty", "passages": [], "document": []}
        check(empty, {"case_id": "synthetic-empty", "items": []})
        passed.append("empty target list yields valid empty delivery")

        bad = base_rewrites()
        bad["items"] = bad["items"][:2]
        rejected = check(base_input(), bad, 1)
        assert any("missing from rewrites: E03" in e for e in rejected["errors"])
        passed.append("missing target passage rejected")

        bad = base_rewrites()
        bad["items"].append({"id": "E09", "replacement": "越界段落", "checklist": []})
        rejected = check(base_input(), bad, 1)
        assert any("scope violation" in e for e in rejected["errors"])
        passed.append("out-of-scope passage id rejected")

        bad = base_rewrites()
        bad["items"][2]["replacement"] = bad["items"][2]["replacement"].replace("，仍需进一步验证", "")
        rejected = check(base_input(), bad, 1)
        assert any("necessary qualifier lost" in e for e in rejected["errors"])
        passed.append("necessary scientific qualifier deletion rejected")

        bad = base_rewrites()
        bad["items"][2]["replacement"] = bad["items"][2]["replacement"].replace("未观察到裂纹扩展（阴性结果）", "裂纹扩展受到抑制")
        rejected = check(base_input(), bad, 1)
        assert any("necessary fact lost" in e for e in rejected["errors"])
        passed.append("negative result deletion/reversal rejected")

        bad = base_rewrites()
        bad["items"][1]["replacement"] = bad["items"][1]["replacement"].replace("92%", "95%")
        rejected = check(base_input(), bad, 1)
        assert any("numbers dropped" in e for e in rejected["errors"])
        assert any("not grounded" in e for e in rejected["errors"])
        passed.append("altered number rejected as dropped + ungrounded")

        bad = base_rewrites()
        bad["items"][1]["replacement"] += "样本量为30。"
        rejected = check(base_input(), bad, 1)
        assert any("not grounded" in e for e in rejected["errors"])
        passed.append("fabricated number absent from original/context rejected")

        bad = base_rewrites()
        bad["items"][1]["replacement"] = bad["items"][1]["replacement"].replace("[3]", "")
        bad["items"][2]["replacement"] += "[3]"
        rejected = check(base_input(), bad, 1)
        assert any("citation lost or moved out" in e for e in rejected["errors"])
        assert any("citation added/moved into" in e for e in rejected["errors"])
        passed.append("citation moved between passages rejected on both ends")

        locked = base_input()
        locked["passages"][1]["lock_verbatim"] = True
        rejected = check(locked, base_rewrites(), 1)
        assert any("lock_verbatim" in e for e in rejected["errors"])
        passed.append("verbatim-locked passage modification rejected")

        bad = base_rewrites()
        bad["items"][1]["checklist"] = bad["items"][1]["checklist"][:1]
        rejected = check(base_input(), bad, 1)
        assert any("checklist missing protected item" in e for e in rejected["errors"])
        bad = base_rewrites()
        bad["items"][1]["checklist"].append({"kind": "fact", "item": "原文不存在的短语", "status": "preserved"})
        rejected = check(base_input(), bad, 1)
        assert any("fabricated" in e for e in rejected["errors"])
        passed.append("checklist missing item and fabricated item rejected")

        bad = base_rewrites()
        bad["items"][0]["retained_reason"] = ""
        rejected = check(base_input(), bad, 1)
        assert any("requires a retained_reason" in e for e in rejected["errors"])
        bad = base_rewrites()
        bad["items"][0]["replacement"] = E01.replace("待冻结", "已确定")
        rejected = check(base_input(), bad, 1)
        assert any("kept_asis but replacement differs" in e for e in rejected["errors"])
        passed.append("kept-asis without reason or with altered text rejected")

        fake_anchor = base_input()
        fake_anchor["passages"][1]["protected"]["facts"].append("原文没有的锚点")
        rejected = check(fake_anchor, base_rewrites(), 1)
        assert any("not verbatim in original" in e for e in rejected["errors"])
        passed.append("fabricated protection anchor in input rejected")

        write(inp, base_input())
        write(rw, base_rewrites())
        assembled = run(["assemble", "--input", str(inp), "--rewrites", str(rw), "--out", str(work / "full.txt")])
        full = (work / "full.txt").read_text(encoding="utf-8")
        assert assembled["untouched_paragraphs"] == 3
        for para in base_input()["document"]:
            if not para["passage_id"]:
                assert para["text"] in full
        assert "初步测试中，系统识别准确率为92%" in full and "具有重要意义" not in full
        mismatch = base_input()
        mismatch["document"][3]["text"] = E02 + "篡改"
        write(inp, mismatch)
        rejected = run(["assemble", "--input", str(inp), "--rewrites", str(rw), "--out", str(work / "bad.txt")], 1)
        assert any("differs from passage original" in e for e in rejected["errors"])
        passed.append("assemble keeps unnumbered paragraphs byte-identical; tampered document rejected")

        write(inp, base_input())
        args = ["check", "--input", str(inp), "--rewrites", str(rw)]
        a = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        b = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        assert hashlib.sha256(a.encode()).hexdigest() == hashlib.sha256(b.encode()).hexdigest()
        passed.append("repeat check byte-identical")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
