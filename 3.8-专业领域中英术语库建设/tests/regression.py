#!/usr/bin/env python3
"""Synthetic regression for bilingual-termbase-builder (3.8). All data invented here."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission" / "scripts" / "termbase.py"

CARD_S1 = "吸附表征：比表面积（specific surface area）指单位质量吸附剂所具有的表面积，常用BET法测定。孔容（pore volume）为单位质量孔的体积。"
CARD_S2 = "IUPAC按孔宽将孔分为微孔（<2 nm）、中孔（2–50 nm）与大孔（>50 nm）。回滞环（hysteresis loop）出现在吸附-脱附等温线中。"


def base_sources():
    return [
        {"id": "S1", "title": "吸附表征讲义（合成）", "card": "S1.txt", "access": "provided"},
        {"id": "S2", "title": "孔分类笔记（合成）", "card": "S2.txt", "access": "provided"},
        {"id": "S3", "title": "回滞环专著（合成，全文未取得）", "card": None, "access": "access_failed"},
    ]


def base_evidence():
    return [
        {"id": "E1", "source_id": "S1", "quote": "比表面积（specific surface area）指单位质量吸附剂所具有的表面积",
         "locator": "S1第1句", "kind": "definition", "read_scope": "来源卡全文（节选）"},
        {"id": "E2", "source_id": "S1", "quote": "孔容（pore volume）为单位质量孔的体积",
         "locator": "S1第2句", "kind": "definition", "read_scope": "来源卡全文（节选）"},
        {"id": "E3", "source_id": "S2", "quote": "微孔（<2 nm）",
         "locator": "S2第1句", "kind": "usage", "read_scope": "来源卡全文（节选）"},
    ]


def base_terms():
    return [
        {"id": "T001", "zh": "比表面积", "en": "specific surface area", "subfield": "吸附表征",
         "definition": "单位质量吸附剂所具有的表面积", "usage_boundary": "常以BET法测定",
         "aliases": ["比表面"], "evidence_ids": ["E1"], "status": "collected"},
        {"id": "T002", "zh": "孔容", "en": "pore volume", "subfield": "孔结构表征",
         "definition": "单位质量孔的体积", "usage_boundary": "以单位质量计",
         "aliases": [], "evidence_ids": ["E2"], "status": "collected"},
        {"id": "T003", "zh": "微孔", "en": "micropore", "subfield": "孔结构表征",
         "definition": "孔宽小于2 nm的孔", "usage_boundary": "IUPAC分类",
         "aliases": [], "evidence_ids": ["E3"], "status": "collected"},
    ]


def base_pending():
    return [
        {"id": "P001", "zh": "膨胀回滞环", "en": "swelling hysteresis loop",
         "reason": "S3全文未取得，仅有关键词线索，定义证据不足", "status": "access_failed", "evidence_ids": []},
        {"id": "P002", "zh": "脱附支", "en": "desorption branch",
         "reason": "旧笔记中英对应与来源概念不一致，需重新核对", "status": "concept_mismatch", "evidence_ids": []},
    ]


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
    with tempfile.TemporaryDirectory(prefix="reg38-", dir=ROOT) as tmp:
        work = Path(tmp)
        cards = work / "source-cards"
        cards.mkdir()
        (cards / "S1.txt").write_text(CARD_S1, encoding="utf-8")
        (cards / "S2.txt").write_text(CARD_S2, encoding="utf-8")
        paths = {name: work / (name + ".json") for name in ("terms", "pending", "sources", "evidence", "changes", "old")}

        def check(terms, pending, sources, evidence, expected=0, changes=None, old=None):
            write_json(paths["terms"], terms)
            write_json(paths["pending"], pending)
            write_json(paths["sources"], sources)
            write_json(paths["evidence"], evidence)
            args = ["check", "--terms", str(paths["terms"]), "--pending", str(paths["pending"]),
                    "--sources", str(paths["sources"]), "--evidence", str(paths["evidence"]), "--cards", str(cards)]
            if changes is not None:
                write_json(paths["changes"], changes)
                args += ["--changes", str(paths["changes"])]
            if old is not None:
                write_json(paths["old"], old)
                args += ["--old", str(paths["old"])]
            return run(args, expected)

        checked = check(base_terms(), base_pending(), base_sources(), base_evidence())
        assert checked["term_count"] == 3 and checked["pending_count"] == 2
        passed.append("grounded terms + honest pending table pass")

        bad = copy.deepcopy(base_evidence())
        bad[0]["quote"] = "比表面积指单位体积吸附剂所具有的表面积"
        rejected = check(base_terms(), base_pending(), base_sources(), bad, 1)
        assert any("not verbatim" in e for e in rejected["errors"])
        passed.append("fabricated evidence quote rejected")

        kw_terms = base_terms() + [
            {"id": "T004", "zh": "回滞环", "en": "hysteresis loop", "subfield": "吸附表征",
             "definition": "吸附-脱附等温线中的环", "usage_boundary": "见S2",
             "aliases": [], "evidence_ids": ["E4"], "status": "collected"}]
        kw_ev = base_evidence() + [{"id": "E4", "source_id": "S2", "quote": "回滞环",
                                    "locator": "S2第2句", "kind": "keyword_hit", "read_scope": "来源卡全文"}]
        rejected = check(kw_terms, base_pending(), base_sources(), kw_ev, 1)
        assert any("keyword occurrence alone" in e for e in rejected["errors"])
        passed.append("keyword-hit-only collected term rejected")

        bad = copy.deepcopy(base_evidence())
        bad[0]["quote"] = "孔容（pore volume）为单位质量孔的体积"
        rejected = check(base_terms(), base_pending(), base_sources(), bad, 1)
        assert any("containing its zh or en expression" in e for e in rejected["errors"])
        passed.append("evidence not containing the term expression rejected")

        dup = base_terms() + [dict(base_terms()[0], id="T005")]
        rejected = check(dup, base_pending(), base_sources(), base_evidence(), 1)
        assert any("duplicate term pair" in e for e in rejected["errors"])
        passed.append("unmerged duplicate term rejected")

        bad = base_pending()
        bad[0]["reason"] = ""
        rejected = check(base_terms(), bad, base_sources(), base_evidence(), 1)
        assert any("missing reason" in e for e in rejected["errors"])
        bad = base_pending()
        bad[0]["status"] = "maybe"
        rejected = check(base_terms(), bad, base_sources(), base_evidence(), 1)
        assert any("status must be one of" in e for e in rejected["errors"])
        passed.append("pending without reason or with invalid status rejected")

        bad = copy.deepcopy(base_evidence())
        bad[0]["source_id"] = "S9"
        rejected = check(base_terms(), base_pending(), base_sources(), bad, 1)
        assert any("unknown source" in e for e in rejected["errors"])
        passed.append("unknown source reference rejected")

        bad = base_sources()
        bad[0]["card"] = "missing.txt"
        rejected = check(base_terms(), base_pending(), bad, base_evidence(), 1)
        assert any("card file missing" in e for e in rejected["errors"])
        passed.append("provided source without readable card rejected")

        checked = check([], [], [], [])
        assert checked["term_count"] == 0
        passed.append("empty library is a valid honest delivery")

        old = [
            {"id": "T001", "zh": "比表面积", "en": "specific surface area", "subfield": "吸附表征",
             "definition": "单位质量吸附剂的表面积（旧表述）", "usage_boundary": "BET法",
             "aliases": [], "evidence_ids": ["E1"], "status": "collected"},
            base_terms()[1],
            {"id": "T005", "zh": "比表面", "en": "specific surface area", "subfield": "吸附表征",
             "definition": "同比表面积", "usage_boundary": "BET法", "aliases": [], "evidence_ids": ["E1"], "status": "collected"},
        ]
        changes = [
            {"id": "CH1", "type": "revise", "term_id": "T001",
             "before": {"definition": "单位质量吸附剂的表面积（旧表述）", "usage_boundary": "BET法"},
             "after": {"definition": "单位质量吸附剂所具有的表面积", "usage_boundary": "常以BET法测定"},
             "justification": "按S1定义句修订", "evidence_ids": ["E1"]},
            {"id": "CH2", "type": "merge", "term_id": "T005", "merge_to": "T001",
             "justification": "比表面为比表面的同概念词形，归并到规范表达", "evidence_ids": ["E1"]},
        ]
        checked = check(base_terms(), base_pending(), base_sources(), base_evidence(), changes=changes, old=old)
        assert checked["status"] == "checked"
        passed.append("maintenance with revise + merge records passes")

        rejected = check(base_terms(), base_pending(), base_sources(), base_evidence(),
                         changes=[changes[0]], old=old, expected=1)
        assert any("silently deleted" in e for e in rejected["errors"])
        passed.append("silent deletion of old term rejected")

        bad = copy.deepcopy(changes)
        del bad[1]["merge_to"]
        rejected = check(base_terms(), base_pending(), base_sources(), base_evidence(), changes=bad, old=old, expected=1)
        assert any("merge without merge_to" in e for e in rejected["errors"])
        passed.append("merge without destination rejected")

        rejected = check(base_terms(), base_pending(), base_sources(), base_evidence(),
                         changes=[changes[1]], old=old, expected=1)
        assert any("without a revise change record" in e for e in rejected["errors"])
        passed.append("unrecorded modification of old term rejected")

        bad = copy.deepcopy(changes)
        bad[0]["before"]["definition"] = "伪造的旧值"
        rejected = check(base_terms(), base_pending(), base_sources(), base_evidence(), changes=bad, old=old, expected=1)
        assert any("fabricated history" in e for e in rejected["errors"])
        passed.append("before value not matching old table rejected")

        for name, value in (("terms", base_terms()), ("pending", base_pending()),
                            ("sources", base_sources()), ("evidence", base_evidence())):
            write_json(work / (name + ".json"), value)
        write_json(work / "changes.json", [])
        (work / "old-terms.json").unlink(missing_ok=True)
        write_json(work / "input.json", {"case_id": "synthetic-term-001",
                                         "brief": {"domain": "多孔材料的气体吸附与孔结构表征", "target_count": 6}})
        assembled = run(["assemble", "--input", str(work / "input.json"), "--work", str(work), "--out", str(work / "out")])
        expected_files = {"terms.json", "pending.json", "sources.json", "evidence.json", "changes.json", "run-log.json", "summary.md"}
        assert set(assembled["files"]) == expected_files
        run_log = json.loads((work / "out" / "run-log.json").read_text(encoding="utf-8"))
        assert run_log["target_met"] is False and run_log["network_used"] is False and run_log["unfinished"]
        summary = (work / "out" / "summary.md").read_text(encoding="utf-8")
        assert "膨胀回滞环" in summary and "离线" in summary
        passed.append("assemble emits full 7-file contract; unmet target reported honestly")

        args = ["check", "--terms", str(paths["terms"]), "--pending", str(paths["pending"]),
                "--sources", str(paths["sources"]), "--evidence", str(paths["evidence"]), "--cards", str(cards)]
        check(base_terms(), base_pending(), base_sources(), base_evidence())
        a = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        b = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        assert hashlib.sha256(a.encode()).hexdigest() == hashlib.sha256(b.encode()).hexdigest()
        passed.append("repeat check byte-identical")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
