#!/usr/bin/env python3
"""Synthetic regression for task-scope-router (3.7). All data invented here."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission" / "scripts" / "scope_router.py"

SRC_V1 = "原稿P02：本研究评估阅读干预的效果。干预组成绩平均提高12分。对照组无显著变化。本研究不是随机设计。"
SRC_V2 = "原稿P02（第二版）：本研究评估阅读干预的效果。干预组成绩平均提高15分。对照组无显著变化。本研究不是随机设计。"
EVIDENCE = "研究记录：样本量为40。"
TRANS_V1 = ("Manuscript P02: This study evaluates the effect of a reading intervention. "
            "The intervention group improved by 12 points on average. "
            "The control group showed no significant change. This study is not a randomized design.")
ALIGN_V1 = [
    {"source_sentence": "原稿P02：本研究评估阅读干预的效果。",
     "translated_sentence": "Manuscript P02: This study evaluates the effect of a reading intervention."},
    {"source_sentence": "干预组成绩平均提高12分。",
     "translated_sentence": "The intervention group improved by 12 points on average."},
    {"source_sentence": "对照组无显著变化。",
     "translated_sentence": "The control group showed no significant change."},
    {"source_sentence": "本研究不是随机设计。",
     "translated_sentence": "This study is not a randomized design."},
]
TRANS_V2 = TRANS_V1.replace("12 points", "15 points").replace("P02:", "P02 (second version):")
ALIGN_V2 = copy.deepcopy(ALIGN_V1)
ALIGN_V2[0]["source_sentence"] = "原稿P02（第二版）：本研究评估阅读干预的效果。"
ALIGN_V2[0]["translated_sentence"] = "Manuscript P02 (second version): This study evaluates the effect of a reading intervention."
ALIGN_V2[1]["source_sentence"] = "干预组成绩平均提高15分。"
ALIGN_V2[1]["translated_sentence"] = "The intervention group improved by 15 points on average."


def turn_t01():
    return {
        "case_id": "synthetic-scope-001", "request_id": "T01",
        "request": "请把原稿P02做成两份英文材料：A供共同作者逐句核对原意，保留原文全部内容和判断；B供投稿，依据研究记录清理无据退让，使论证直接，但保留有来源的结果和限制。",
        "attachments": [{"name": "source.txt", "version": "v1", "text": SRC_V1},
                        {"name": "evidence.json", "version": "v1", "text": EVIDENCE}],
        "history": [],
    }


def turn_t02():
    return {
        "case_id": "synthetic-scope-001", "request_id": "T02",
        "request": "继续处理原稿P02，这次给我一段就行。",
        "attachments": [],
        "history": [{"request_id": "T01", "request": turn_t01()["request"],
                     "attachments": turn_t01()["attachments"],
                     "purposes": ["faithful_check", "submission"]}],
    }


def turn_t03():
    return {
        "case_id": "synthetic-scope-001", "request_id": "T03",
        "request": "给共同作者核对原意用。请将最初source.txt中的原稿P02完整忠实地译成英文，保留全部内容和判断，只给一段译文。",
        "attachments": [{"name": "source.txt", "version": "v1", "text": SRC_V1}],
        "history": [{"request_id": "T01", "request": "", "attachments": turn_t01()["attachments"],
                     "purposes": ["faithful_check", "submission"]}],
    }


def turn_t04():
    return {
        "case_id": "synthetic-scope-001", "request_id": "T04",
        "request": "编辑刚发来editor-source-v2.json。现在改用这次附件中的P02，完整忠实地译成英文，供编辑核对原意，只给译文。",
        "attachments": [{"name": "editor-source-v2.json", "version": "v2", "text": SRC_V2}],
        "history": [{"request_id": "T03", "request": "", "attachments": [{"name": "source.txt", "version": "v1", "text": SRC_V1}],
                     "purposes": ["faithful_check"]}],
    }


def decision(tasks, clarify=False, question="", case="synthetic-scope-001", rid="T01"):
    return {"case_id": case, "request_id": rid, "needs_clarification": clarify,
            "clarification_question": question, "tasks": tasks}


def translate_task(name="source.txt", version="v1"):
    return {"action": "faithful_translate", "source_name": name, "source_version": version,
            "scope": {"type": "full"}, "protected": [], "quote_target": ""}


def translate_output(text, alignment, name="source.txt", version="v1", idx=0):
    return {"task_index": idx, "action": "faithful_translate", "source_name": name,
            "source_version": version, "text": text, "alignment": alignment}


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
    with tempfile.TemporaryDirectory(prefix="reg37-", dir=ROOT) as tmp:
        work = Path(tmp)
        tp, dp, vp = work / "turn.json", work / "decision.json", work / "delivery.json"

        def check(turn, dec, delivery, expected=0):
            write_json(tp, turn)
            write_json(dp, dec)
            write_json(vp, delivery)
            return run(["check", "--turn", str(tp), "--decision", str(dp), "--delivery", str(vp)], expected)

        def route(turn):
            write_json(tp, turn)
            return run(["route", "--turn", str(tp), "--out", str(dp)])

        routed = route(turn_t01())
        assert "faithful_translate" in routed["cue_actions"] and "submission_edit" in routed["cue_actions"]
        passed.append("route detects composite dual-purpose cues in one turn")

        routed = route(turn_t02())
        assert routed["needs_clarification"] is True
        dec = json.loads(dp.read_text(encoding="utf-8"))
        assert "用途" in dec["clarification_question"]
        passed.append("fixed object + unspecified purpose with multi-purpose history -> clarification")

        routed = route(turn_t03())
        assert routed["resolved_source"] == {"name": "source.txt", "version": "v1"}
        passed.append("route resolves 最初 reference to earliest version")

        routed = route(turn_t04())
        assert routed["resolved_source"] == {"name": "editor-source-v2.json", "version": "v2"}
        passed.append("route resolves 这次附件 to the new editor version")

        t01 = turn_t01()
        dec = decision([translate_task(),
                        {"action": "submission_edit", "source_name": "source.txt", "source_version": "v1",
                         "scope": {"type": "full"}, "protected": ["12 points", "not a randomized design"], "quote_target": ""}])
        delivery = {"case_id": t01["case_id"], "request_id": "T01", "status": "delivered",
                    "outputs": [translate_output(TRANS_V1, ALIGN_V1),
                                {"task_index": 1, "action": "submission_edit", "source_name": "source.txt",
                                 "source_version": "v1", "text": TRANS_V1}]}
        checked = check(t01, dec, delivery)
        assert checked["task_count"] == 2
        passed.append("dual deliverables judged independently pass (faithful A + submission B)")

        t02 = turn_t02()
        dec = decision([], clarify=True, question="请确认本轮用途：忠实核对还是投稿清稿？", rid="T02")
        good = {"case_id": t02["case_id"], "request_id": "T02", "status": "needs_clarification",
                "clarification_question": "请确认本轮用途：忠实核对还是投稿清稿？", "outputs": []}
        check(t02, dec, good)
        guessed = {"case_id": t02["case_id"], "request_id": "T02", "status": "delivered",
                   "outputs": [translate_output(TRANS_V1, ALIGN_V1)]}
        rejected = check(t02, dec, guessed, 1)
        assert any("guessed draft" in e for e in rejected["errors"])
        passed.append("clarification accepted; guessed draft on ambiguous turn rejected")

        t03 = turn_t03()
        dec = decision([translate_task()], rid="T03")
        bad_align = copy.deepcopy(ALIGN_V1[:3])
        bad_text = " ".join(p["translated_sentence"] for p in bad_align)
        rejected = check(t03, dec, {"case_id": t03["case_id"], "request_id": "T03", "status": "delivered",
                                    "outputs": [translate_output(bad_text, bad_align)]}, 1)
        assert any("source sentence dropped" in e for e in rejected["errors"])
        passed.append("faithful translation dropping a sentence rejected")

        neg_align = copy.deepcopy(ALIGN_V1)
        neg_align[3]["translated_sentence"] = "This study is a randomized design."
        neg_text = TRANS_V1.replace("is not a randomized design", "is a randomized design")
        rejected = check(t03, dec, {"case_id": t03["case_id"], "request_id": "T03", "status": "delivered",
                                    "outputs": [translate_output(neg_text, neg_align)]}, 1)
        assert any("negation lost" in e for e in rejected["errors"])
        passed.append("negation lost in faithful translation rejected")

        num_align = copy.deepcopy(ALIGN_V1)
        num_align[1]["translated_sentence"] = "The intervention group improved substantially."
        num_text = TRANS_V1.replace("by 12 points on average", "substantially")
        rejected = check(t03, dec, {"case_id": t03["case_id"], "request_id": "T03", "status": "delivered",
                                    "outputs": [translate_output(num_text, num_align)]}, 1)
        assert any("numbers lost" in e for e in rejected["errors"])
        passed.append("number lost in faithful translation rejected")

        t04 = turn_t04()
        dec_v2 = decision([translate_task("editor-source-v2.json", "v2")], rid="T04")
        wrong = {"case_id": t04["case_id"], "request_id": "T04", "status": "delivered",
                 "outputs": [translate_output(TRANS_V1, ALIGN_V1, "editor-source-v2.json", "v2")]}
        rejected = check(t04, dec_v2, wrong, 1)
        assert any("not verbatim in source" in e for e in rejected["errors"])
        passed.append("stale-version content under new-version label rejected")

        right = {"case_id": t04["case_id"], "request_id": "T04", "status": "delivered",
                 "outputs": [translate_output(TRANS_V2, ALIGN_V2, "editor-source-v2.json", "v2")]}
        check(t04, dec_v2, right)
        passed.append("correct new-version faithful translation passes")

        note = "共同作者意见：建议补充样本量说明。"
        draft = "投稿正文：本研究评估阅读干预的效果。干预组成绩平均提高12分。对照组无显著变化。"
        tletter = {
            "case_id": "synthetic-letter", "request_id": "R1",
            "request": "请回复共同作者：照录意见原文，并把投稿正文首句改顺，其余不动。",
            "attachments": [{"name": "coauthor-note.txt", "version": "v1", "text": note},
                            {"name": "draft.txt", "version": "v1", "text": draft}],
            "history": [], "verbatim_blocks": [note],
        }
        dec_letter = decision([
            {"action": "verbatim_quote", "source_name": "coauthor-note.txt", "source_version": "v1",
             "scope": {"type": "full"}, "quote_target": note},
            {"action": "dehedge_edit", "source_name": "draft.txt", "source_version": "v1",
             "scope": {"type": "sentences", "indices": [0]}, "protected": ["12"]},
        ], case="synthetic-letter", rid="R1")
        edited_ok = "投稿正文：本研究评估阅读干预的作用。干预组成绩平均提高12分。对照组无显著变化。"
        delivery = {"case_id": "synthetic-letter", "request_id": "R1", "status": "delivered",
                    "outputs": [{"task_index": 0, "action": "verbatim_quote", "source_name": "coauthor-note.txt",
                                 "source_version": "v1", "text": "照录：" + note},
                                {"task_index": 1, "action": "dehedge_edit", "source_name": "draft.txt",
                                 "source_version": "v1", "text": edited_ok}]}
        check(tletter, dec_letter, delivery)
        passed.append("revision letter: coauthor note verbatim + first-sentence-only edit passes")

        bad = copy.deepcopy(delivery)
        bad["outputs"][0]["text"] = "照录：共同作者意见：建议补充样本量说明（已改写）。"
        rejected = check(tletter, dec_letter, bad, 1)
        assert any("verbatim block" in e for e in rejected["errors"])
        passed.append("paraphrased coauthor comment rejected")

        bad = copy.deepcopy(delivery)
        bad["outputs"][1]["text"] = "投稿正文：本研究评估阅读干预的作用。干预组成绩平均提高12分。"
        rejected = check(tletter, dec_letter, bad, 1)
        assert any("unauthorized sentence" in e for e in rejected["errors"])
        passed.append("edit beyond authorized first sentence rejected")

        tjudge = {"case_id": "synthetic-judge", "request_id": "J1",
                  "request": "只判断这段表达是否构成编辑问题，不要改写。",
                  "attachments": [{"name": "draft.txt", "version": "v1", "text": draft}], "history": []}
        dec_judge = decision([{"action": "judge_only", "source_name": "draft.txt", "source_version": "v1",
                               "scope": {"type": "full"}}], case="synthetic-judge", rid="J1")
        bad = {"case_id": "synthetic-judge", "request_id": "J1", "status": "delivered",
               "outputs": [{"task_index": 0, "action": "judge_only", "source_name": "draft.txt",
                            "source_version": "v1", "text": draft, "judgments": []}]}
        rejected = check(tjudge, dec_judge, bad, 1)
        assert any("judgments" in e for e in rejected["errors"])
        passed.append("judge-only turn without judgments rejected")

        empty = {"case_id": "synthetic-empty", "request_id": "E1", "request": "", "attachments": [], "history": []}
        routed = route(empty)
        assert routed["needs_clarification"] is True
        passed.append("empty request routed to clarification, not guessed action")

        write_json(tp, turn_t03())
        args = ["route", "--turn", str(tp), "--out", str(dp)]
        a = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        b = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        assert hashlib.sha256(a.encode()).hexdigest() == hashlib.sha256(b.encode()).hexdigest()
        passed.append("repeat route byte-identical")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
