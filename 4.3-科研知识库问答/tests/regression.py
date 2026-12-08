#!/usr/bin/env python3
"""Synthetic regression for the 4.3 source-linked QA skill.

Core invariant under test: every answered claim needs verbatim in-library
evidence; out-of-library questions must be declared insufficient, never
answered with fabricated sources.
"""
import copy
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/kbqa.py"

DEVICE_TEXT = "器件 A 的光电转换效率为 24.5%，在 65 摄氏度下老化 500 小时后保持 90% 初始效率。\n\n添加剂工程使用 氯化甲胺 改善结晶质量。\n"
REPORT_TEXT = "器件 A 在 85 摄氏度下老化 200 小时后效率保持 85%。\n"
V2_TEXT = "器件 A 修订稿：光电转换效率复核为 24.1%。\n"


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"expected exit {expected}, got {completed.returncode}: {completed.stdout}\n{completed.stderr}")
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError:
        raise AssertionError(completed.stdout + completed.stderr)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def contract():
    return {
        "type": "object",
        "required": ["case_id", "status", "answers", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "answers": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["question_id", "status", "answer"],
                    "properties": {
                        "question_id": {"type": "string"},
                        "status": {"type": "string", "enum": ["answered", "insufficient_evidence", "conflicting_evidence"]},
                        "answer": {"type": "string", "minLength": 1},
                    },
                },
            },
            "uncertainty": {"type": "array"},
        },
    }


def build_library(root):
    files = {
        "notes/device-a.md": DEVICE_TEXT,
        "notes/zz-copy.md": DEVICE_TEXT,
        "notes/device-a_v2.md": V2_TEXT,
        "reports/稳定性报告.md": REPORT_TEXT,
        "locked.md": "restricted content\n",
    }
    for rel, text in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    os.chmod(root / "locked.md", 0)


def questions():
    return [
        {"question_id": "Q1", "question": "器件 A 的光电转换效率是多少？"},
        {"question_id": "Q2", "question": "器件 B 的开路电压是多少？"},
        {"question_id": "Q3", "question": "器件 A 的老化温度与时长是多少？"},
    ]


def answers():
    return {"answers": [
        {"question_id": "Q1", "status": "answered",
         "answer": "器件 A 的光电转换效率为 24.5%。",
         "claims": [{"claim": "光电转换效率为 24.5%",
                     "citations": [{"file": "notes/device-a.md", "chunk_id": "notes/device-a.md#p001",
                                    "quote": "光电转换效率为 24.5%"}]}],
         "missing": [], "conflict_notes": ""},
        {"question_id": "Q2", "status": "insufficient_evidence",
         "answer": "知识库中没有器件 B 的任何记录，无法回答其开路电压。",
         "claims": [], "missing": ["库内没有器件 B 的文档或数据"], "conflict_notes": ""},
        {"question_id": "Q3", "status": "conflicting_evidence",
         "answer": "两份文件对老化条件记载不一致：65 摄氏度 500 小时 vs 85 摄氏度 200 小时。",
         "claims": [
             {"claim": "65 摄氏度下老化 500 小时",
              "citations": [{"file": "notes/device-a.md", "chunk_id": "notes/device-a.md#p001",
                             "quote": "在 65 摄氏度下老化 500 小时后保持 90% 初始效率"}]},
             {"claim": "85 摄氏度下老化 200 小时",
              "citations": [{"file": "reports/稳定性报告.md", "chunk_id": "reports/稳定性报告.md#p001",
                             "quote": "在 85 摄氏度下老化 200 小时后效率保持 85%"}]},
         ],
         "missing": [], "conflict_notes": "device-a.md 与 稳定性报告.md 的老化温度与时长互相矛盾，需人工裁定版本"},
    ]}


def final_result(index, answers_obj):
    return {
        "case_id": index["case_id"],
        "status": "complete",
        "answers": [
            {"question_id": item["question_id"], "status": item["status"], "answer": item["answer"],
             "claims": copy.deepcopy(item["claims"]), "missing": list(item["missing"])}
            for item in answers_obj["answers"]
        ],
        "uncertainty": ["Q3 证据冲突未裁定；locked.md 无读取权限未纳入检索"],
    }


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        library = work / "library"
        library.mkdir()
        build_library(library)
        case = {"case_id": "synthetic-kbqa-001", "output_contract": contract(), "questions": questions()}
        write(work / "case.json", case)
        indexed = run(["index", "--root", str(library), "--out", str(work / "scan"), "--case", str(work / "case.json")])
        assert indexed["file_count"] == 5 and indexed["unreadable_count"] == 1 and indexed["duplicate_copies"] == 1, indexed
        index_path = work / "scan/index.json"
        index = read(index_path)
        by_rel = {entry["relpath"]: entry for entry in index["files"]}
        assert by_rel["notes/zz-copy.md"]["duplicate_of"] == "notes/device-a.md"
        assert by_rel["notes/device-a.md"]["version_candidate_group"] == by_rel["notes/device-a_v2.md"]["version_candidate_group"] != ""
        assert by_rel["locked.md"]["readable"] is False and "PermissionError" in by_rel["locked.md"]["error"]
        chunk = next(c for c in index["chunks"] if c["chunk_id"] == "notes/device-a.md#p001")
        assert chunk["text"].startswith("器件 A 的光电转换效率为 24.5%") and chunk["line_start"] == 1
        passed.append("index: verbatim chunks with coordinates, duplicate canonical, version candidates, unreadable recorded")

        base_answers = answers()
        write(work / "answers.json", base_answers)
        run(["verify", "--index", str(index_path), "--answers", str(work / "answers.json")], 1)
        passed.append("unverified index blocks verify")

        index["index_verified"] = True
        write(index_path, index)
        retrieved = run(["retrieve", "--index", str(index_path), "--query", "光电转换效率", "--topk", "3"])
        assert retrieved["hits"] and retrieved["hits"][0]["chunk_id"] == "notes/device-a.md#p001", retrieved
        assert "notes/zz-copy.md" in retrieved["excluded_duplicate_files"]
        assert all(hit["file"] != "notes/zz-copy.md" for hit in retrieved["hits"])
        again = run(["retrieve", "--index", str(index_path), "--query", "光电转换效率", "--topk", "3"])
        assert again == retrieved
        run(["retrieve", "--index", str(index_path), "--query", "光电", "--topk", "0"], 2)
        passed.append("retrieve: deterministic canonical-only hits with coordinates; topk<=0 rejected")

        verified = run(["verify", "--index", str(index_path), "--answers", str(work / "answers.json")])
        assert verified["status"] == "verified" and verified["answer_count"] == 3
        passed.append("answered/insufficient/conflicting answers with verbatim in-library evidence accepted")

        def reject(mutate, needle):
            bad = copy.deepcopy(base_answers)
            mutate(bad)
            write(work / "bad-answers.json", bad)
            rejected = run(["verify", "--index", str(index_path), "--answers", str(work / "bad-answers.json")], 1)
            assert any(needle in message for message in rejected["errors"]), (needle, rejected)

        reject(lambda a: a["answers"][0]["claims"][0]["citations"][0].update(file="notes/不存在.md"), "out-of-library sources are forbidden")
        reject(lambda a: a["answers"][0]["claims"][0]["citations"][0].update(quote="效率大约接近四分之一"), "not found verbatim")
        reject(lambda a: a["answers"][0]["claims"][0]["citations"][0].update(chunk_id="notes/device-a.md#p002"), "not found verbatim")
        reject(lambda a: a["answers"][0]["claims"][0]["citations"][0].update(chunk_id="notes/device-a.md#p999"), "does not exist")
        reject(lambda a: a["answers"][0]["claims"][0]["citations"][0].update(file="notes/zz-copy.md", chunk_id="notes/zz-copy.md#p001"), "cite the canonical copy")
        reject(lambda a: a["answers"][0]["claims"][0]["citations"][0].update(file="locked.md", chunk_id="locked.md#p001"), "unreadable")
        reject(lambda a: a["answers"].pop(1), "missing answers: Q2")
        reject(lambda a: a["answers"][0]["claims"].clear(), "at least one claim")
        reject(lambda a: a["answers"][1].update(claims=[{"claim": "器件 B 开路电压 1.2 V", "citations": [{"file": "notes/device-a.md", "chunk_id": "notes/device-a.md#p001", "quote": "器件 A"}]}]), "must not carry claims")
        reject(lambda a: a["answers"][1].update(missing=[]), "nonempty missing list")
        reject(lambda a: a["answers"][2]["claims"].pop(), "at least two distinct library files")
        reject(lambda a: a["answers"][2].update(conflict_notes=""), "conflict_notes")
        passed.append("fabricated source, paraphrase, wrong chunk, duplicate/unreadable citation, 漏项, evidence-free answer, fake insufficient and single-source conflict rejected")

        device = library / "notes/device-a.md"
        device.write_text(DEVICE_TEXT + "事后追加的一行。\n", encoding="utf-8")
        rejected = run(["verify", "--index", str(index_path), "--answers", str(work / "answers.json")], 1)
        assert any("changed or vanished since indexing" in message for message in rejected["errors"]), rejected
        device.write_text(DEVICE_TEXT, encoding="utf-8")
        run(["verify", "--index", str(index_path), "--answers", str(work / "answers.json")])
        passed.append("library drift after indexing detected; re-verification passes after restore")

        result = final_result(index, base_answers)
        write(work / "result.json", result)
        checked = run(["check", "--index", str(index_path), "--answers", str(work / "answers.json"), "--result", str(work / "result.json")])
        assert checked["status"] == "checked", checked
        passed.append("valid contract-bound result accepted")

        dropped = copy.deepcopy(result)
        dropped["answers"] = dropped["answers"][:-1]
        write(work / "dropped.json", dropped)
        rejected = run(["check", "--index", str(index_path), "--answers", str(work / "answers.json"), "--result", str(work / "dropped.json")], 1)
        assert any("covers 2 of 3" in message for message in rejected["errors"]), rejected
        drifted = copy.deepcopy(result)
        drifted["answers"][0]["status"] = "insufficient_evidence"
        write(work / "drifted.json", drifted)
        rejected = run(["check", "--index", str(index_path), "--answers", str(work / "answers.json"), "--result", str(work / "drifted.json")], 1)
        assert any("status mismatch" in message for message in rejected["errors"]), rejected
        paraphrased = copy.deepcopy(result)
        paraphrased["answers"][0]["claims"][0]["citations"][0]["quote"] = "效率约为四分之一"
        write(work / "paraphrased.json", paraphrased)
        rejected = run(["check", "--index", str(index_path), "--answers", str(work / "answers.json"), "--result", str(work / "paraphrased.json")], 1)
        assert any("tampered or fabricated citation" in message for message in rejected["errors"]), rejected
        stripped = copy.deepcopy(result)
        stripped["answers"][0]["claims"] = []
        stripped["answers"][0]["answer"] = "效率约为四分之一"
        write(work / "stripped.json", stripped)
        rejected = run(["check", "--index", str(index_path), "--answers", str(work / "answers.json"), "--result", str(work / "stripped.json")], 1)
        assert any("no verbatim in-library evidence quote" in message for message in rejected["errors"]), rejected
        invented = copy.deepcopy(result)
        invented["answers"][1]["claims"] = [{"claim": "器件 B 开路电压 1.2 V", "citations": []}]
        write(work / "invented.json", invented)
        rejected = run(["check", "--index", str(index_path), "--answers", str(work / "answers.json"), "--result", str(work / "invented.json")], 1)
        assert any("invents claims" in message for message in rejected["errors"]), rejected
        partial = copy.deepcopy(result)
        partial["status"] = "partial"
        write(work / "partial.json", partial)
        run(["check", "--index", str(index_path), "--answers", str(work / "answers.json"), "--result", str(work / "partial.json")], 1)
        passed.append("result 漏项, status drift, paraphrased final quote, invented insufficient claims and partial status rejected")

        empty_library = work / "empty-library"
        empty_library.mkdir()
        empty_case = {"case_id": "synthetic-kbqa-empty", "output_contract": contract(),
                      "questions": [{"question_id": "Q1", "question": "器件 A 的效率是多少？"}]}
        write(work / "empty-case.json", empty_case)
        empty_scan = run(["index", "--root", str(empty_library), "--out", str(work / "empty"), "--case", str(work / "empty-case.json")])
        assert empty_scan["file_count"] == 0 and empty_scan["chunk_count"] == 0
        empty_index = read(work / "empty/index.json")
        empty_index["index_verified"] = True
        write(work / "empty/index.json", empty_index)
        empty_answers = {"answers": [{"question_id": "Q1", "status": "insufficient_evidence",
                                      "answer": "知识库为空，没有任何可引用的依据。", "claims": [],
                                      "missing": ["知识库目录为空"], "conflict_notes": ""}]}
        write(work / "empty/answers.json", empty_answers)
        run(["verify", "--index", str(work / "empty/index.json"), "--answers", str(work / "empty/answers.json")])
        write(work / "empty/result.json", final_result(empty_index, empty_answers))
        run(["check", "--index", str(work / "empty/index.json"), "--answers", str(work / "empty/answers.json"), "--result", str(work / "empty/result.json")])
        fabricate = copy.deepcopy(empty_answers)
        fabricate["answers"][0] = {"question_id": "Q1", "status": "answered", "answer": "24.5%",
                                   "claims": [{"claim": "24.5%", "citations": [{"file": "a.md", "chunk_id": "a.md#p001", "quote": "24.5%"}]}],
                                   "missing": [], "conflict_notes": ""}
        write(work / "empty/fabricate.json", fabricate)
        rejected = run(["verify", "--index", str(work / "empty/index.json"), "--answers", str(work / "empty/fabricate.json")], 1)
        assert any("out-of-library" in message for message in rejected["errors"]), rejected
        passed.append("empty library: honest insufficient accepted, fabricated answer rejected")

        run(["index", "--root", str(work / "no-such-dir"), "--out", str(work / "bad")], 2)
        passed.append("nonexistent library root rejected")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
